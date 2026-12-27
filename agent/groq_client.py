"""Bounded, privacy-gated Groq client using PathGuard's existing LLM contract."""
from __future__ import annotations

import json
import math
import os
import re
import threading
import time
from dataclasses import replace
from typing import Any, Callable

from agent.llm import LLMCallRecord

GROQ_API_BASE = "https://api.groq.com/openai/v1"
GROQ_MODELS = frozenset({"qwen/qwen3.8-27b", "openai/gpt-oss-120b"})
_PACE_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0


class GroqRequestError(RuntimeError):
    """Sanitized Groq failure; provider text and request contents are never included."""

    def __init__(self, category: str, retry_after_s: float | None = None):
        super().__init__(f"Groq request failed ({category}).")
        self.category = category
        self.retry_after_s = retry_after_s


class GroqClient:
    def __init__(self, model: str, *, api_key: str | None = None,
                 free_plan_confirmed: bool = False, data_controls_confirmed: bool = False,
                 max_input_tokens: int = 12_000, max_output_tokens: int = 3_000,
                 max_total_tokens: int = 15_000, max_calls: int = 3,
                 timeout_s: int = 90, reasoning_effort: str = "low",
                 min_request_interval_s: float = 6.1,
                 max_retry_after_s: float = 15.0,
                 completion: Any = None, sleep: Callable[[float], None] = time.sleep,
                 monotonic: Callable[[], float] = time.monotonic):
        if model not in GROQ_MODELS:
            raise ValueError("GROQ_MODEL must be one of the supported PathGuard Groq model IDs.")
        key = api_key or os.getenv("GROQ_API_KEY")
        if not key:
            raise ValueError("GROQ_API_KEY is missing.")
        if not free_plan_confirmed:
            raise ValueError("Confirm the Groq free plan before enabling inference.")
        if not data_controls_confirmed:
            raise ValueError("Confirm Groq data controls before sending repository context.")
        if min(max_input_tokens, max_output_tokens, max_total_tokens, max_calls, timeout_s) < 1:
            raise ValueError("Groq token, call, and timeout budgets must be positive.")
        if min_request_interval_s < 0 or max_retry_after_s < 0:
            raise ValueError("Groq pacing and retry limits must not be negative.")
        if reasoning_effort not in {"none", "low", "medium", "high"}:
            raise ValueError("GROQ_REASONING_EFFORT is unsupported.")
        if completion is None:
            try:
                from litellm import completion as completion_fn
            except ImportError as error:
                raise RuntimeError("Install the mini-agent extra for LiteLLM support.") from error
            completion = completion_fn
        self.model = model
        self._key = key
        self._completion = completion
        self.max_input_tokens = max_input_tokens
        self.max_output_tokens = max_output_tokens
        self.max_total_tokens = max_total_tokens
        self.max_calls = max_calls
        self.timeout_s = timeout_s
        self.reasoning_effort = reasoning_effort
        self.min_request_interval_s = min_request_interval_s
        self.max_retry_after_s = max_retry_after_s
        self._sleep = sleep
        self._monotonic = monotonic
        self.calls: list[LLMCallRecord] = []

    def complete(self, system: str, user: str, schema: dict | None = None) -> str:
        estimated = (len(system) + len(user) + 2) // 3
        if estimated > self.max_input_tokens:
            raise ValueError("Groq input-token budget exceeded.")
        if len(self.calls) >= self.max_calls:
            raise RuntimeError("Groq per-job request budget exhausted.")
        kwargs = {
            "model": "groq/" + self.model,
            "api_key": self._key,
            "api_base": GROQ_API_BASE,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": user}],
            "max_tokens": self.max_output_tokens,
            "timeout": self.timeout_s,
            "temperature": 0.1,
            "reasoning_effort": self.reasoning_effort,
            "response_format": {"type": "json_object"},
            "num_retries": 0,
        }
        estimated_total = estimated
        if estimated_total + self.max_output_tokens > self.max_total_tokens:
            raise ValueError("Groq total token budget exceeded.")

        for retry in range(2):
            self._pace()
            started = self._monotonic()
            try:
                response = self._completion(**kwargs)
            except Exception as error:  # provider exception text may include private request data
                category, retry_after = _classify_provider_error(error)
                elapsed = int((self._monotonic() - started) * 1000)
                if category == "rate_limited" and retry == 0 and retry_after is not None:
                    if retry_after > 60:
                        category = "quota_exhausted"
                    elif retry_after <= self.max_retry_after_s and len(self.calls) + 1 < self.max_calls:
                        self.calls.append(LLMCallRecord(
                            self.model, elapsed, estimated_prompt_tokens=estimated,
                            success=False, error_category="rate_limited"))
                        self._sleep(retry_after)
                        continue
                self.calls.append(LLMCallRecord(
                    self.model, elapsed, estimated_prompt_tokens=estimated,
                    success=False, error_category=category))
                raise GroqRequestError(category, retry_after) from None

            record_count_before = len(self.calls)
            try:
                record = self._parse_response(response, started, estimated)
            except GroqRequestError as error:
                if len(self.calls) == record_count_before:
                    self.calls.append(LLMCallRecord(
                        self.model, int((self._monotonic() - started) * 1000),
                        estimated_prompt_tokens=estimated, success=False,
                        error_category=error.category))
                raise
            prompt = record["record"].prompt_tokens
            completion = record["record"].completion_tokens
            if prompt is not None and prompt > self.max_input_tokens:
                self.calls.append(replace(record["record"], success=False,
                                          error_category="input_token_budget_exceeded"))
                raise GroqRequestError("input_token_budget_exceeded")
            if completion is not None and completion > self.max_output_tokens:
                self.calls.append(replace(record["record"], success=False,
                                          error_category="output_token_budget_exceeded"))
                raise GroqRequestError("output_token_budget_exceeded")
            # reasoning_tokens are a subset of completion_tokens in OpenAI-compatible usage.
            if prompt is not None and completion is not None and prompt + completion > self.max_total_tokens:
                self.calls.append(replace(record["record"], success=False,
                                          error_category="total_token_budget_exceeded"))
                raise GroqRequestError("total_token_budget_exceeded")
            self.calls.append(record["record"])
            return record["content"]
        raise GroqRequestError("rate_limited")

    def _pace(self) -> None:
        global _LAST_REQUEST_AT
        if self.min_request_interval_s == 0:
            return
        with _PACE_LOCK:
            now = self._monotonic()
            wait = max(0.0, self.min_request_interval_s - (now - _LAST_REQUEST_AT))
            if wait:
                self._sleep(wait)
            _LAST_REQUEST_AT = self._monotonic()

    def _parse_response(self, response: Any, started: float, estimated: int) -> dict:
        usage = response.get("usage", {}) if isinstance(response, dict) else getattr(response, "usage", None)
        prompt = _field(usage, "prompt_tokens")
        completion = _field(usage, "completion_tokens")
        details = _field(usage, "completion_tokens_details") or {}
        reasoning = _field(details, "reasoning_tokens")
        cost = _field(usage, "cost")
        try:
            cost_value = float(cost) if cost is not None else None
        except (TypeError, ValueError, OverflowError):
            raise GroqRequestError("malformed_cost") from None
        if cost_value is not None and (not math.isfinite(cost_value) or cost_value < 0):
            raise GroqRequestError("malformed_cost")
        # Model IDs carry published prices. Only account-level free-plan use is allowed;
        # if the provider reports a charge, fail the call rather than accepting it.
        if cost_value is not None and cost_value > 0:
            raise GroqRequestError("nonzero_cost")
        choices = _field(response, "choices")
        if not isinstance(choices, (list, tuple)) or not choices:
            raise GroqRequestError("malformed_choices")
        choice = choices[0]
        message = _field(choice, "message")
        content = _field(message, "content")
        finish = _field(choice, "finish_reason")
        elapsed = int((self._monotonic() - started) * 1000)
        if not isinstance(content, str) or not content.strip():
            category = "output_budget_exhausted" if finish in {"length", "max_tokens"} else "empty_content"
            rec = LLMCallRecord(self.model, elapsed, prompt_tokens=prompt,
                                completion_tokens=completion,
                                estimated_prompt_tokens=estimated if prompt is None else None,
                                cost_usd=cost_value, success=False, error_category=category,
                                finish_reason=finish, reasoning_tokens=reasoning)
            self.calls.append(rec)
            raise GroqRequestError(category)
        try:
            decoded = json.loads(content)
            if not isinstance(decoded, dict):
                raise ValueError
        except (TypeError, ValueError):
            rec = LLMCallRecord(self.model, elapsed, prompt_tokens=prompt,
                                completion_tokens=completion,
                                estimated_prompt_tokens=estimated if prompt is None else None,
                                cost_usd=cost_value, success=False, error_category="invalid_json",
                                finish_reason=finish, reasoning_tokens=reasoning)
            self.calls.append(rec)
            raise GroqRequestError("invalid_json") from None
        return {"content": content, "record": LLMCallRecord(
            self.model, elapsed, prompt_tokens=prompt, completion_tokens=completion,
            estimated_prompt_tokens=estimated if prompt is None else None, cost_usd=cost_value,
            finish_reason=finish, reasoning_tokens=reasoning)}


def _field(obj: Any, name: str) -> Any:
    return obj.get(name) if isinstance(obj, dict) else getattr(obj, name, None)


def _classify_provider_error(error: Exception) -> tuple[str, float | None]:
    response = getattr(error, "response", None)
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    status = status or getattr(response, "status_code", None)
    headers = getattr(response, "headers", None) or getattr(error, "headers", None) or {}
    retry_after = _retry_after(headers)
    if status in {401, 403}:
        return "authentication", retry_after
    if status == 429:
        message = (str(getattr(error, "message", "") or "") + " " + str(error)).casefold()
        remaining = headers.get("x-ratelimit-remaining-requests") if hasattr(headers, "get") else None
        reset = headers.get("x-ratelimit-reset-requests") if hasattr(headers, "get") else None
        remaining_tokens = headers.get("x-ratelimit-remaining-tokens") if hasattr(headers, "get") else None
        reset_tokens = headers.get("x-ratelimit-reset-tokens") if hasattr(headers, "get") else None
        if ("per day" in message or "daily" in message or "quota exceeded" in message
                or (remaining == "0" and _duration_seconds(reset) > 60)
                or (remaining_tokens == "0" and _duration_seconds(reset_tokens) > 60)):
            return "quota_exhausted", retry_after
        return "rate_limited", retry_after
    if status in {408, 504} or "timeout" in type(error).__name__.casefold():
        return "timeout", retry_after
    if status is not None:
        return "provider_error", retry_after
    name = type(error).__name__.casefold()
    if any(word in name for word in ("connect", "network", "connection")):
        return "connectivity", retry_after
    return "provider_error", retry_after


def _retry_after(headers: Any) -> float | None:
    if not hasattr(headers, "get"):
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    try:
        value = float(raw)
        return value if math.isfinite(value) and value >= 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _duration_seconds(value: Any) -> float:
    if not value:
        return 0.0
    text = str(value).strip().casefold()
    try:
        if text.endswith("ms"):
            return float(text[:-2]) / 1000
        if text.endswith("s"):
            return float(text[:-1])
        if text.endswith("m"):
            return float(text[:-1]) * 60
        if text.endswith("h"):
            return float(text[:-1]) * 3600
        if text.endswith("d"):
            return float(text[:-1]) * 86400
        return float(text)
    except (TypeError, ValueError, OverflowError):
        match = re.fullmatch(r"(?:(\d+)m)?(?:(\d+(?:\.\d+)?)s)?", text)
        if not match:
            return 0.0
        return int(match.group(1) or 0) * 60 + float(match.group(2) or 0)
