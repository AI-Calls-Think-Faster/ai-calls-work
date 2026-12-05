"""Клиент LLM: OpenAI-совместимый /chat/completions с ротацией моделей, ключей и диск-кэшем.

Бесплатный тариф Groq даёт каждой модели свои 8K токенов в минуту и 200K в сутки
на всю организацию (проверено по документации 05.12.2026). Поэтому:

- модели идут цепочкой от лучшей к запасной, следующая берётся, когда текущая
  упёрлась в лимит, снята с API или ответила невалидным JSON;
- модель, вернувшая 429, пропускается до конца `retry-after`, чтобы каждый запрос
  не тратил лишний вызов на заведомый отказ;
- одинаковый запрос не уходит в сеть дважды: ответ лежит на диске под ключом
  основной модели, даже если его дала запасная;
- ключей может быть несколько. Лимиты Groq считаются на организацию, поэтому
  ротация добавляет запас, только если ключи из разных организаций. Сначала
  лучшая модель перебирается на всех ключах и лишь потом уступает запасной;
  429 и пауза до `retry-after` считаются для пары «ключ × модель». Стартовый
  ключ сдвигается с каждым вызовом, чтобы нагрузка шла по ключам ровно, а не
  выжигала первый до 429.

Принцип ротации перенесён из Shorthack (`app/llm_client.py`).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# Без User-Agent Groq отвечает 403 (проверено в Shorthack на живых вызовах).
USER_AGENT = "ivi-search/0.1"

# Строгая JSON-схема (constrained decoding) на Groq есть только у gpt-oss.
# Остальные модели получают ту же схему в режиме best-effort, ответ проверяет validate.
STRICT_SCHEMA_MODELS = frozenset({"openai/gpt-oss-120b", "openai/gpt-oss-20b"})
# У gpt-oss рассуждения тарифицируются как выход и съедают лимит токенов в минуту.
LOW_REASONING_MODELS = STRICT_SCHEMA_MODELS

# Сколько ждать модель после 429 без заголовка retry-after.
DEFAULT_COOLDOWN_S = 60.0
# Сколько не трогать ключ после 401/403. Не навсегда: Groq отвечает 403 и на гео-блок,
# тогда отказ общий для всех ключей и проходит после смены сети.
AUTH_COOLDOWN_S = 600.0
_TRANSPORT_ERRORS = (httpx.TimeoutException, httpx.TransportError)


class LLMUnavailable(Exception):
    """Ни одна модель цепочки не дала валидный ответ. В `reasons` — почему отказала каждая."""

    def __init__(self, reasons: dict[str, str]):
        super().__init__("; ".join(f"{m}: {r}" for m, r in reasons.items()) or "пустая цепочка моделей")
        self.reasons = reasons


class LLMAuthError(LLMUnavailable):
    """Все ключи отклонены (401/403) или не заданы: перебирать модели бесполезно."""


@dataclass
class LLMResult:
    data: dict[str, Any]
    model: str
    cached: bool
    usage: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0
    key_index: int | None = None  # номер ключа в ротации, None для ответа из кэша


class _SkipModel(Exception):
    """Эта модель не справилась на любом ключе, переходим к следующей модели."""


class _SkipKey(Exception):
    """Лимит этого ключа на эту модель исчерпан (429), пробуем ту же модель другим ключом."""


class _KeyRejected(Exception):
    """Ключ отклонён (401/403), убираем его из ротации на AUTH_COOLDOWN_S."""


class LLMClient:
    def __init__(
        self,
        *,
        api_keys: str | Sequence[str],
        base_url: str,
        models: Sequence[str],
        timeout_s: float = 30,
        cache_dir: Path | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        clock: Callable[[], float] = time.monotonic,
        retry_pause_s: float = 1.0,
    ):
        if not models:
            raise ValueError("нужна хотя бы одна модель")
        self.models = tuple(models)
        if isinstance(api_keys, str):
            api_keys = [api_keys]
        self._keys = tuple(dict.fromkeys(k.strip() for k in api_keys if k and k.strip()))
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._timeout = timeout_s
        self._cache_dir = cache_dir
        self._transport = transport
        self._clock = clock
        self._retry_pause_s = retry_pause_s
        # (номер ключа, модель) → когда снова можно; номер ключа → когда снова можно после 401/403.
        self._cooldown_until: dict[tuple[int, str], float] = {}
        self._key_blocked_until: dict[int, float] = {}
        self._next_start = 0

    # --- кэш -------------------------------------------------------------------------

    @staticmethod
    def _key(model: str, messages: list[dict], schema: dict | None) -> str:
        raw = json.dumps([model, messages, schema], ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _read_cache(self, key: str) -> tuple[dict, str] | None:
        if self._cache_dir is None:
            return None
        path = self._cache_dir / f"{key}.json"
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            return raw["data"], raw["model"]
        except (OSError, ValueError, KeyError, TypeError):
            return None  # нет файла или он битый: считаем промахом, а не падаем

    def _write_cache(self, key: str, data: dict, model: str) -> None:
        if self._cache_dir is None:
            return
        self._cache_dir.mkdir(parents=True, exist_ok=True)
        payload = json.dumps({"model": model, "data": data}, ensure_ascii=False)
        (self._cache_dir / f"{key}.json").write_text(payload, encoding="utf-8")

    # --- запрос ----------------------------------------------------------------------

    def _body(self, model: str, messages: list[dict], schema: dict | None, schema_name: str, max_tokens: int) -> dict:
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": 0,
            "max_completion_tokens": max_tokens,
        }
        if schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": schema_name, "schema": schema, "strict": model in STRICT_SCHEMA_MODELS},
            }
        else:
            body["response_format"] = {"type": "json_object"}
        if model in LOW_REASONING_MODELS:
            body["reasoning_effort"] = "low"
        return body

    async def _post(self, client: httpx.AsyncClient, key: str, body: dict) -> httpx.Response:
        """Один повтор через паузу — только на сеть, таймаут и 5xx той же модели."""
        headers = {"Authorization": f"Bearer {key}"}
        for attempt in (1, 2):
            try:
                resp = await client.post(self._url, json=body, headers=headers)
                if resp.status_code < 500:
                    return resp
                reason = f"HTTP {resp.status_code}"
            except _TRANSPORT_ERRORS as exc:
                reason = type(exc).__name__
            if attempt == 1:
                await asyncio.sleep(self._retry_pause_s)
        raise _SkipModel(f"{reason} после повтора")

    def _cool_down(self, slot: tuple[int, str], resp: httpx.Response) -> None:
        try:
            wait = float(resp.headers.get("retry-after", DEFAULT_COOLDOWN_S))
        except ValueError:
            wait = DEFAULT_COOLDOWN_S
        self._cooldown_until[slot] = self._clock() + wait

    def _key_order(self) -> list[int]:
        """Ключи со сдвигом старта на каждый вызов: k1,k2,k3 → k2,k3,k1 → …"""
        n = len(self._keys)
        start = self._next_start % n
        self._next_start += 1
        return [(start + i) % n for i in range(n)]

    def _live_keys(self) -> list[int]:
        now = self._clock()
        return [i for i in range(len(self._keys)) if self._key_blocked_until.get(i, 0) <= now]

    async def _try_model(
        self,
        client: httpx.AsyncClient,
        key_index: int,
        model: str,
        body: dict,
        validate: Callable[[dict], Any] | None,
    ) -> tuple[dict, dict]:
        # Groq изредка отвечает 400 json_validate_failed, повтор того же запроса обычно
        # проходит (опыт Hack&Change). Поэтому на невалидный JSON — одна повторная попытка.
        for attempt in (1, 2):
            resp = await self._post(client, self._keys[key_index], body)
            status = resp.status_code
            if status in (401, 403):
                raise _KeyRejected(f"HTTP {status}: ключ отклонён")
            if status == 429:
                self._cool_down((key_index, model), resp)
                raise _SkipKey("429: лимит исчерпан")
            # 413 — запрос больше лимита модели, лимит одинаков на всех ключах.
            if status == 413:
                raise _SkipModel("413: запрос больше лимита модели")
            if status >= 400:
                detail = resp.text[:300]
                if "json_validate_failed" in detail and attempt == 1:
                    continue
                # 404 и model_decommissioned — модель сняли; остальные 400 — тоже к следующей.
                raise _SkipModel(f"HTTP {status}: {detail}")
            try:
                payload = resp.json()
                content = payload["choices"][0]["message"]["content"] or ""
                data = json.loads(content)
                if not isinstance(data, dict):
                    raise ValueError("ответ не JSON-объект")
                if validate is not None:
                    validate(data)
            except Exception as exc:  # noqa: BLE001 — любая порча ответа = «модель не справилась»
                if attempt == 1:
                    continue
                raise _SkipModel(f"невалидный ответ: {exc}") from exc
            return data, payload.get("usage") or {}
        raise _SkipModel("невалидный JSON дважды")

    async def complete_json(
        self,
        messages: list[dict],
        *,
        schema: dict | None = None,
        schema_name: str = "response",
        max_tokens: int = 1500,
        validate: Callable[[dict], Any] | None = None,
    ) -> LLMResult:
        """Ответ модели в виде JSON-объекта.

        Порядок: кэш → для каждой модели цепочки все живые ключи (пропуская пары,
        что ждут после 429) → `LLMUnavailable` с причиной по каждой модели.
        """
        primary_key = self._key(self.models[0], messages, schema)
        cached = self._read_cache(primary_key)
        if cached is not None:
            logger.info("llm cache=hit model=%s", cached[1])
            return LLMResult(data=cached[0], model=cached[1], cached=True)

        if not self._live_keys():
            raise LLMAuthError({"*": "нет ключа API" if not self._keys else "все ключи отклонены (401/403)"})

        reasons: dict[str, str] = {}
        order = self._key_order()
        headers = {"User-Agent": USER_AGENT}
        async with httpx.AsyncClient(timeout=self._timeout, headers=headers, transport=self._transport) as client:
            for model in self.models:
                body = self._body(model, messages, schema, schema_name, max_tokens)
                notes: list[str] = []
                for ki in order:
                    label = f"k{ki + 1}"  # в логах и причинах только номер ключа, не сам ключ
                    now = self._clock()
                    if self._key_blocked_until.get(ki, 0) > now:
                        continue
                    wait = self._cooldown_until.get((ki, model), 0) - now
                    if wait > 0:
                        notes.append(f"{label} ждёт после 429 ещё {wait:.0f} с")
                        continue
                    started = time.perf_counter()
                    try:
                        data, usage = await self._try_model(client, ki, model, body, validate)
                    except _SkipKey as exc:
                        notes.append(f"{label}: {exc}")
                        logger.warning("llm model=%s key=%s отказ: %s", model, label, exc)
                        continue
                    except _KeyRejected as exc:
                        self._key_blocked_until[ki] = self._clock() + AUTH_COOLDOWN_S
                        notes.append(f"{label}: {exc}")
                        logger.warning("llm key=%s снят из ротации на %.0f с: %s", label, AUTH_COOLDOWN_S, exc)
                        continue
                    except _SkipModel as exc:
                        notes.append(f"{label}: {exc}")
                        logger.warning("llm model=%s key=%s отказ: %s", model, label, exc)
                        break
                    latency_ms = round((time.perf_counter() - started) * 1000)
                    logger.info(
                        "llm cache=miss model=%s key=%s tokens=%s latency_ms=%s",
                        model, label, usage.get("total_tokens", "?"), latency_ms,
                    )
                    # Ответ запасной модели кладём и под ключ основной: иначе прогрев, попавший
                    # на 429, ничего не прогреет и на защите тот же запрос снова уйдёт в сеть.
                    self._write_cache(primary_key, data, model)
                    return LLMResult(
                        data=data, model=model, cached=False, usage=usage,
                        latency_ms=latency_ms, key_index=ki,
                    )
                reasons[model] = "; ".join(notes) or "нет доступного ключа"
                if not self._live_keys():
                    raise LLMAuthError(reasons)
        raise LLMUnavailable(reasons)
