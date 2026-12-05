"""Ротация моделей, ключей и провайдеров в LLMClient без сети: ответы API подделаны через httpx.MockTransport."""
import asyncio
import json

import httpx
import pytest

from src.ml.llm import AUTH_COOLDOWN_S, LLMAuthError, LLMClient, LLMUnavailable, Provider

MODELS = ("big", "small", "spare")


def ok(data: dict, tokens: int = 10) -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps(data)}}],
        "usage": {"total_tokens": tokens},
    })


class Fake:
    """Отвечает по сценарию: model → список ответов по очереди (последний повторяется)."""

    def __init__(self, script: dict[str, list[httpx.Response]]):
        self.script = script
        self.calls: list[str] = []
        self.bodies: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.calls.append(body["model"])
        self.bodies.append(body)
        queue = self.script[body["model"]]
        return queue.pop(0) if len(queue) > 1 else queue[0]


def client(fake: Fake, now: list[float] | None = None, cache_dir=None) -> LLMClient:
    clock = (lambda: now[0]) if now is not None else (lambda: 0.0)
    return LLMClient(
        api_keys="test", base_url="http://llm", models=MODELS,
        transport=httpx.MockTransport(fake), clock=clock, retry_pause_s=0, cache_dir=cache_dir,
    )


def run(coro):
    return asyncio.run(coro)


MSG = [{"role": "user", "content": "json"}]


def test_primary_model_answers():
    fake = Fake({"big": [ok({"a": 1})]})
    result = run(client(fake).complete_json(MSG))
    assert result.data == {"a": 1} and result.model == "big" and fake.calls == ["big"]


def test_429_rotates_and_cools_down_until_retry_after():
    now = [0.0]
    fake = Fake({
        "big": [httpx.Response(429, headers={"retry-after": "30"}), ok({"from": "big"})],
        "small": [ok({"from": "small"})],
    })
    llm = client(fake, now)
    assert run(llm.complete_json(MSG)).model == "small"
    # пока идёт пауза, основная модель не дёргается вовсе
    assert run(llm.complete_json(MSG + [{"role": "user", "content": "2"}])).model == "small"
    assert fake.calls == ["big", "small", "small"]
    now[0] = 31
    assert run(llm.complete_json(MSG + [{"role": "user", "content": "3"}])).model == "big"


def test_413_and_decommissioned_model_rotate():
    fake = Fake({
        "big": [httpx.Response(413)],
        "small": [httpx.Response(400, json={"error": {"code": "model_decommissioned"}})],
        "spare": [ok({"x": 1})],
    })
    assert run(client(fake).complete_json(MSG)).model == "spare"


def test_json_validate_failed_is_retried_on_same_model():
    fake = Fake({"big": [httpx.Response(400, text='{"error":{"code":"json_validate_failed"}}'), ok({"x": 1})]})
    result = run(client(fake).complete_json(MSG))
    assert result.model == "big" and fake.calls == ["big", "big"]


def test_invalid_output_twice_moves_to_next_model():
    def validate(d):
        if "ok" not in d:
            raise ValueError("нет поля ok")

    fake = Fake({"big": [ok({"bad": 1})], "small": [ok({"ok": 1})]})
    result = run(client(fake).complete_json(MSG, validate=validate))
    assert result.model == "small" and fake.calls == ["big", "big", "small"]


def test_5xx_retried_once_then_next_model():
    fake = Fake({"big": [httpx.Response(503)], "small": [ok({"x": 1})]})
    result = run(client(fake).complete_json(MSG))
    assert result.model == "small" and fake.calls == ["big", "big", "small"]


def test_auth_error_stops_rotation():
    fake = Fake({"big": [httpx.Response(401)]})
    with pytest.raises(LLMAuthError):
        run(client(fake).complete_json(MSG))
    assert fake.calls == ["big"]


def test_all_models_fail_reports_each_reason():
    fake = Fake({m: [httpx.Response(429)] for m in MODELS})
    with pytest.raises(LLMUnavailable) as err:
        run(client(fake).complete_json(MSG))
    assert set(err.value.reasons) == set(MODELS)


def test_fallback_answer_is_cached_under_primary_key(tmp_path):
    fake = Fake({"big": [httpx.Response(429)], "small": [ok({"x": 1})]})
    llm = client(fake, cache_dir=tmp_path)
    run(llm.complete_json(MSG))
    again = run(llm.complete_json(MSG))
    assert again.cached and again.model == "small" and fake.calls == ["big", "small"]


def test_strict_schema_only_for_gpt_oss():
    fake = Fake({"openai/gpt-oss-120b": [httpx.Response(429)], "qwen/qwen3.8-27b": [ok({"x": 1})]})
    llm = LLMClient(
        api_keys="t", base_url="http://llm", models=("openai/gpt-oss-120b", "qwen/qwen3.8-27b"),
        transport=httpx.MockTransport(fake), retry_pause_s=0,
    )
    run(llm.complete_json(MSG, schema={"type": "object"}))
    gpt, qwen = fake.bodies
    assert gpt["response_format"]["json_schema"]["strict"] is True and gpt["reasoning_effort"] == "low"
    assert qwen["response_format"]["json_schema"]["strict"] is False and "reasoning_effort" not in qwen


# --- ротация ключей ----------------------------------------------------------------------

class KeyFake:
    """Отвечает по сценарию «ключ:модель» → ответы; без сценария — ok. Пишет пары вызовов."""

    def __init__(self, script: dict[str, list[httpx.Response]] | None = None):
        self.script = script or {}
        self.calls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        key = request.headers["Authorization"].removeprefix("Bearer ")
        slot = f"{key}:{json.loads(request.content)['model']}"
        self.calls.append(slot)
        queue = self.script.get(slot)
        if not queue:
            return ok({"slot": slot})
        return queue.pop(0) if len(queue) > 1 else queue[0]


def keyed(fake: KeyFake, keys=("A", "B"), now: list[float] | None = None) -> LLMClient:
    clock = (lambda: now[0]) if now is not None else (lambda: 0.0)
    return LLMClient(
        api_keys=keys, base_url="http://llm", models=("big", "small"),
        transport=httpx.MockTransport(fake), clock=clock, retry_pause_s=0,
    )


def msg(n: int) -> list[dict]:
    return [{"role": "user", "content": str(n)}]


def test_429_on_one_key_keeps_best_model_on_another_key():
    fake = KeyFake({"A:big": [httpx.Response(429, headers={"retry-after": "30"})]})
    result = run(keyed(fake).complete_json(msg(1)))
    assert result.model == "big" and result.key_index == 1 and fake.calls == ["A:big", "B:big"]


def test_key_cooldown_is_per_key_and_model():
    now = [0.0]
    fake = KeyFake({"A:big": [httpx.Response(429, headers={"retry-after": "30"}), ok({"x": 1})]})
    llm = keyed(fake, now=now)
    for n in range(4):
        assert run(llm.complete_json(msg(n))).model == "big"
    # пока у пары A×big пауза, A на big больше не дёргается, хотя старт ротации сдвигается
    assert fake.calls.count("A:big") == 1
    now[0] = 31
    run(llm.complete_json(msg(10)))
    run(llm.complete_json(msg(11)))
    assert fake.calls.count("A:big") == 2


def test_keys_alternate_to_spread_load():
    fake = KeyFake()
    llm = keyed(fake)
    used = [run(llm.complete_json(msg(n))).key_index for n in range(4)]
    assert used == [0, 1, 0, 1]


def test_rejected_key_leaves_rotation_for_a_while():
    now = [0.0]
    fake = KeyFake({"A:big": [httpx.Response(401)]})
    llm = keyed(fake, now=now)
    assert run(llm.complete_json(msg(1))).key_index == 1
    for n in range(2, 5):
        run(llm.complete_json(msg(n)))
    assert fake.calls.count("A:big") == 1  # отклонённый ключ не трогаем ни на одной модели
    now[0] = AUTH_COOLDOWN_S + 1
    run(llm.complete_json(msg(20)))
    run(llm.complete_json(msg(21)))
    assert fake.calls.count("A:big") == 2


def test_all_keys_rejected_raises_auth_error():
    fake = KeyFake({"A:big": [httpx.Response(401)], "B:big": [httpx.Response(403)]})
    with pytest.raises(LLMAuthError):
        run(keyed(fake).complete_json(msg(1)))
    assert sorted(fake.calls) == ["A:big", "B:big"]


def test_413_skips_model_on_all_keys():
    fake = KeyFake({"A:big": [httpx.Response(413)], "B:big": [httpx.Response(413)]})
    result = run(keyed(fake).complete_json(msg(1)))
    assert result.model == "small" and fake.calls == ["A:big", "A:small"]


def test_no_keys_fails_without_network():
    fake = KeyFake()
    with pytest.raises(LLMAuthError):
        run(keyed(fake, keys=("", " ")).complete_json(msg(1)))
    assert fake.calls == []


def test_keys_never_leak_into_reasons():
    fake = KeyFake({f"{k}:{m}": [httpx.Response(429)] for k in ("sekretA", "sekretB") for m in ("big", "small")})
    with pytest.raises(LLMUnavailable) as err:
        run(keyed(fake, keys=("sekretA", "sekretB")).complete_json(msg(1)))
    assert "sekret" not in str(err.value) and "k1" in str(err.value)


# --- несколько провайдеров ----------------------------------------------------------------

class ProvFake:
    """Отвечает по сценарию «хост:ключ:модель» → ответы; без сценария — ok. Пишет вызовы и тела."""

    def __init__(self, script: dict[str, list[httpx.Response]] | None = None):
        self.script = script or {}
        self.calls: list[str] = []
        self.bodies: list[dict] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        key = request.headers["Authorization"].removeprefix("Bearer ")
        slot = f"{request.url.host}:{key}:{body['model']}"
        self.calls.append(slot)
        self.bodies.append(body)
        queue = self.script.get(slot)
        if not queue:
            return ok({"slot": slot})
        return queue.pop(0) if len(queue) > 1 else queue[0]


def multi(fake: ProvFake, *, models, groq_keys=("G",), itmai_keys=("M",), thinking=False) -> LLMClient:
    itmai = Provider(base_url="http://itmai/v1", api_keys=itmai_keys, strict_schema=True,
                     thinking=thinking, reasoning_budget=4000)
    return LLMClient(
        api_keys=groq_keys, base_url="http://groq/v1", models=models,
        transport=httpx.MockTransport(fake), retry_pause_s=0, providers={"itmai": itmai},
    )


def test_prefix_routes_to_provider_without_prefix_in_body():
    fake = ProvFake()
    result = run(multi(fake, models=("itmai:deepseek", "big")).complete_json(MSG, schema={"type": "object"}))
    assert result.model == "itmai:deepseek" and fake.calls == ["itmai:M:deepseek"]
    body = fake.bodies[0]
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["max_completion_tokens"] == 1500  # без размышлений запас не добавляется


def test_thinking_adds_reasoning_budget():
    fake = ProvFake()
    run(multi(fake, models=("itmai:qwen",), thinking=True).complete_json(MSG, max_tokens=1000))
    assert fake.bodies[0]["chat_template_kwargs"] == {"enable_thinking": True}
    assert fake.bodies[0]["max_completion_tokens"] == 5000


def test_default_provider_body_is_unchanged():
    fake = ProvFake()
    run(multi(fake, models=("big", "itmai:qwen")).complete_json(MSG, schema={"type": "object"}))
    assert fake.calls == ["groq:G:big"]
    assert "chat_template_kwargs" not in fake.bodies[0]
    assert fake.bodies[0]["response_format"]["json_schema"]["strict"] is False


def test_unknown_prefix_stays_with_default_provider():
    fake = ProvFake()
    run(multi(fake, models=("other:model",)).complete_json(MSG))
    assert fake.calls == ["groq:G:other:model"]


def test_provider_without_key_is_skipped():
    fake = ProvFake()
    result = run(multi(fake, models=("itmai:deepseek", "big"), itmai_keys=("",)).complete_json(MSG))
    assert result.model == "big" and fake.calls == ["groq:G:big"]


def test_only_second_provider_has_key():
    fake = ProvFake()
    result = run(multi(fake, models=("big", "itmai:deepseek"), groq_keys=()).complete_json(MSG))
    assert result.model == "itmai:deepseek" and fake.calls == ["itmai:M:deepseek"]


def test_no_key_anywhere_fails_without_network():
    fake = ProvFake()
    with pytest.raises(LLMAuthError):
        run(multi(fake, models=("big", "itmai:deepseek"), groq_keys=(), itmai_keys=()).complete_json(MSG))
    assert fake.calls == []


def test_rejected_provider_key_does_not_block_other_provider():
    fake = ProvFake({"itmai:M:deepseek": [httpx.Response(403)]})
    llm = multi(fake, models=("itmai:deepseek", "big"))
    assert run(llm.complete_json(msg(1))).model == "big"
    assert run(llm.complete_json(msg(2))).model == "big"
    assert fake.calls == ["itmai:M:deepseek", "groq:G:big", "groq:G:big"]


def test_provider_reasons_name_key_slot_not_secret():
    fake = ProvFake({"itmai:sekretM:deepseek": [httpx.Response(429)], "groq:sekretG:big": [httpx.Response(429)]})
    with pytest.raises(LLMUnavailable) as err:
        run(multi(fake, models=("itmai:deepseek", "big"), groq_keys=("sekretG",), itmai_keys=("sekretM",))
            .complete_json(MSG))
    assert "sekret" not in str(err.value) and "itmai:k1" in str(err.value)


class SlowTransport(httpx.AsyncBaseTransport):
    """Отвечает с задержкой и считает, сколько запросов было в работе одновременно."""

    def __init__(self):
        self.active = 0
        self.peak = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.active += 1
        self.peak = max(self.peak, self.active)
        await asyncio.sleep(0.02)
        self.active -= 1
        return ok({"x": 1})


def test_max_parallel_serializes_requests_per_key():
    transport = SlowTransport()
    prov = Provider(base_url="http://itmai/v1", api_keys=("M",), max_parallel=1)
    llm = LLMClient(api_keys=(), base_url="http://groq/v1", models=("itmai:deepseek",),
                    transport=transport, retry_pause_s=0, providers={"itmai": prov})

    async def burst():
        return await asyncio.gather(*(llm.complete_json(msg(n)) for n in range(3)))

    assert len(run(burst())) == 3 and transport.peak == 1
    run(burst())  # новый цикл событий: семафор прошлого цикла не мешает


BUSY = {"retry-after": "60", "rate_limit_type": "max_parallel_requests"}


def test_busy_key_is_polled_not_cooled_for_a_minute():
    fake = ProvFake({"itmai:M:deepseek": [httpx.Response(429, headers=BUSY), httpx.Response(429, headers=BUSY),
                                          ok({"x": 1})]})
    prov = Provider(base_url="http://itmai/v1", api_keys=("M",), busy_wait_s=10, busy_poll_s=0)
    llm = LLMClient(api_keys=(), base_url="http://groq/v1", models=("itmai:deepseek",),
                    transport=httpx.MockTransport(fake), retry_pause_s=0, providers={"itmai": prov})
    assert run(llm.complete_json(MSG)).model == "itmai:deepseek"
    assert fake.calls == ["itmai:M:deepseek"] * 3


def test_busy_key_after_wait_budget_cools_down_briefly():
    now = [0.0]
    fake = ProvFake({"itmai:M:deepseek": [httpx.Response(429, headers=BUSY), ok({"x": 1})]})
    prov = Provider(base_url="http://itmai/v1", api_keys=("M",), busy_wait_s=0, busy_poll_s=2)
    llm = LLMClient(api_keys=("G",), base_url="http://groq/v1", models=("itmai:deepseek", "big"),
                    transport=httpx.MockTransport(fake), clock=lambda: now[0], retry_pause_s=0,
                    providers={"itmai": prov})
    assert run(llm.complete_json(msg(1))).model == "big"
    now[0] = 3  # пауза — busy_poll_s, а не retry-after: 60
    assert run(llm.complete_json(msg(2))).model == "itmai:deepseek"
