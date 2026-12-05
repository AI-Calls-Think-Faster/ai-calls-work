"""Ротация моделей в LLMClient без сети: ответы Groq подделаны через httpx.MockTransport."""
import asyncio
import json

import httpx
import pytest

from src.ml.llm import LLMAuthError, LLMClient, LLMUnavailable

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
        api_key="test", base_url="http://llm", models=MODELS,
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
        api_key="t", base_url="http://llm", models=("openai/gpt-oss-120b", "qwen/qwen3.8-27b"),
        transport=httpx.MockTransport(fake), retry_pause_s=0,
    )
    run(llm.complete_json(MSG, schema={"type": "object"}))
    gpt, qwen = fake.bodies
    assert gpt["response_format"]["json_schema"]["strict"] is True and gpt["reasoning_effort"] == "low"
    assert qwen["response_format"]["json_schema"]["strict"] is False and "reasoning_effort" not in qwen
