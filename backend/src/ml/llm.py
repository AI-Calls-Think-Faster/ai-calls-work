"""Клиент LLM: OpenAI-совместимый /chat/completions с ротацией моделей и диск-кэшем.

Бесплатный тариф Groq даёт каждой модели свои 8K токенов в минуту и 200K в сутки
на всю организацию (проверено по документации 05.12.2026). Поэтому:

- модели идут цепочкой от лучшей к запасной, следующая берётся, когда текущая
  упёрлась в лимит, снята с API или ответила невалидным JSON;
- модель, вернувшая 429, пропускается до конца `retry-after`, чтобы каждый запрос
  не тратил лишний вызов на заведомый отказ;
- одинаковый запрос не уходит в сеть дважды: ответ лежит на диске под ключом
  основной модели, даже если его дала запасная.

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
_TRANSPORT_ERRORS = (httpx.TimeoutException, httpx.TransportError)


class LLMUnavailable(Exception):
    """Ни одна модель цепочки не дала валидный ответ. В `reasons` — почему отказала каждая."""

    def __init__(self, reasons: dict[str, str]):
        super().__init__("; ".join(f"{m}: {r}" for m, r in reasons.items()) or "пустая цепочка моделей")
        self.reasons = reasons


class LLMAuthError(LLMUnavailable):
    """Ключ отклонён (401/403). Перебирать модели бесполезно: ключ у всех общий."""


@dataclass
class LLMResult:
    data: dict[str, Any]
    model: str
    cached: bool
    usage: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0


class _SkipModel(Exception):
    """Эта модель не справилась, переходим к следующей."""


class LLMClient:
    def __init__(
        self,
        *,
        api_key: str,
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
        self._api_key = api_key
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._timeout = timeout_s
        self._cache_dir = cache_dir
        self._transport = transport
        self._clock = clock
        self._retry_pause_s = retry_pause_s
        self._cooldown_until: dict[str, float] = {}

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

    async def _post(self, client: httpx.AsyncClient, body: dict) -> httpx.Response:
        """Один повтор через паузу — только на сеть, таймаут и 5xx той же модели."""
        for attempt in (1, 2):
            try:
                resp = await client.post(self._url, json=body)
                if resp.status_code < 500:
                    return resp
                reason = f"HTTP {resp.status_code}"
            except _TRANSPORT_ERRORS as exc:
                reason = type(exc).__name__
            if attempt == 1:
                await asyncio.sleep(self._retry_pause_s)
        raise _SkipModel(f"{reason} после повтора")

    def _cool_down(self, model: str, resp: httpx.Response) -> None:
        try:
            wait = float(resp.headers.get("retry-after", DEFAULT_COOLDOWN_S))
        except ValueError:
            wait = DEFAULT_COOLDOWN_S
        self._cooldown_until[model] = self._clock() + wait

    async def _try_model(
        self,
        client: httpx.AsyncClient,
        model: str,
        body: dict,
        validate: Callable[[dict], Any] | None,
    ) -> tuple[dict, dict]:
        # Groq изредка отвечает 400 json_validate_failed, повтор того же запроса обычно
        # проходит (опыт Hack&Change). Поэтому на невалидный JSON — одна повторная попытка.
        for attempt in (1, 2):
            resp = await self._post(client, body)
            status = resp.status_code
            if status in (401, 403):
                raise LLMAuthError({model: f"HTTP {status}: ключ отклонён"})
            if status == 429:
                self._cool_down(model, resp)
                raise _SkipModel("429: лимит исчерпан")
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

        Порядок: кэш → модели цепочки по очереди (пропуская те, что ждут после 429) →
        `LLMUnavailable` с причиной по каждой модели.
        """
        primary_key = self._key(self.models[0], messages, schema)
        cached = self._read_cache(primary_key)
        if cached is not None:
            logger.info("llm cache=hit model=%s", cached[1])
            return LLMResult(data=cached[0], model=cached[1], cached=True)

        reasons: dict[str, str] = {}
        headers = {"Authorization": f"Bearer {self._api_key}", "User-Agent": USER_AGENT}
        async with httpx.AsyncClient(timeout=self._timeout, headers=headers, transport=self._transport) as client:
            for model in self.models:
                wait = self._cooldown_until.get(model, 0) - self._clock()
                if wait > 0:
                    reasons[model] = f"ждёт после 429 ещё {wait:.0f} с"
                    continue
                started = time.perf_counter()
                body = self._body(model, messages, schema, schema_name, max_tokens)
                try:
                    data, usage = await self._try_model(client, model, body, validate)
                except _SkipModel as exc:
                    reasons[model] = str(exc)
                    logger.warning("llm model=%s отказ: %s", model, exc)
                    continue
                latency_ms = round((time.perf_counter() - started) * 1000)
                logger.info(
                    "llm cache=miss model=%s tokens=%s latency_ms=%s",
                    model, usage.get("total_tokens", "?"), latency_ms,
                )
                # Ответ запасной модели кладём и под ключ основной: иначе прогрев, попавший
                # на 429, ничего не прогреет и на защите тот же запрос снова уйдёт в сеть.
                self._write_cache(primary_key, data, model)
                return LLMResult(data=data, model=model, cached=False, usage=usage, latency_ms=latency_ms)
        raise LLMUnavailable(reasons)
