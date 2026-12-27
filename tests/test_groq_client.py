from __future__ import annotations

from types import SimpleNamespace

import pytest

from agent.groq_client import GROQ_API_BASE, GroqClient, GroqRequestError


def ok_response(content='{"patch":"ok"}', *, prompt=20, completion=12, reasoning=3,
                finish="stop", cost=None):
    usage = {"prompt_tokens": prompt, "completion_tokens": completion,
             "completion_tokens_details": {"reasoning_tokens": reasoning}}
    if cost is not None:
        usage["cost"] = cost
    return {"choices": [{"message": {"content": content}, "finish_reason": finish}],
            "usage": usage}


def make_client(completion, **kwargs):
    return GroqClient(
        "qwen/qwen3.8-27b", api_key="fake", free_plan_confirmed=True,
        data_controls_confirmed=True, min_request_interval_s=0,
        completion=completion, **kwargs)


def test_groq_request_uses_direct_api_structured_json_and_captures_usage():
    sent = {}
    client = make_client(lambda **kwargs: sent.update(kwargs) or ok_response())
    assert client.complete("system", "user", {"type": "object"}) == '{"patch":"ok"}'
    assert sent["model"] == "groq/qwen/qwen3.8-27b"
    assert sent["api_base"] == GROQ_API_BASE
    assert sent["response_format"] == {"type": "json_object"}
    assert sent["reasoning_effort"] == "low"
    assert sent["num_retries"] == 0
    assert client.calls[0].prompt_tokens == 20
    assert client.calls[0].completion_tokens == 12
    assert client.calls[0].reasoning_tokens == 3
    assert client.calls[0].finish_reason == "stop"


@pytest.mark.parametrize("free,privacy,message", [
    (False, True, "free plan"), (True, False, "data controls"),
])
def test_groq_requires_account_plan_and_data_control_confirmation(free, privacy, message):
    with pytest.raises(ValueError, match=message):
        GroqClient("openai/gpt-oss-120b", api_key="fake", free_plan_confirmed=free,
                   data_controls_confirmed=privacy, completion=lambda **_: ok_response())


def test_groq_rejects_unsupported_model_and_malformed_json():
    with pytest.raises(ValueError, match="supported PathGuard Groq model IDs"):
        GroqClient("unknown/model", api_key="fake", free_plan_confirmed=True,
                   data_controls_confirmed=True, completion=lambda **_: ok_response())
    client = make_client(lambda **_: ok_response("not json"))
    with pytest.raises(GroqRequestError) as failure:
        client.complete("s", "u")
    assert failure.value.category == "invalid_json"
    assert client.calls[0].error_category == "invalid_json"


def test_groq_enforces_total_token_budget_and_per_job_call_cap():
    client = make_client(lambda **_: ok_response(prompt=30, completion=20),
                         max_input_tokens=100, max_output_tokens=30, max_total_tokens=40,
                         max_calls=1)
    with pytest.raises(GroqRequestError, match="total_token_budget_exceeded"):
        client.complete("s", "u")
    assert not client.calls[0].success
    with pytest.raises(RuntimeError, match="request budget"):
        client.complete("s", "u")


def test_groq_retries_once_after_short_retry_after_and_respects_delay():
    class Limited(Exception):
        status_code = 429
        response = SimpleNamespace(status_code=429, headers={"retry-after": "2"})

    responses = iter([Limited("private"), ok_response()])
    delays = []
    def respond(**_):
        value = next(responses)
        if isinstance(value, BaseException):
            raise value
        return value

    client = make_client(respond, sleep=delays.append, max_retry_after_s=3)
    assert client.complete("s", "u") == '{"patch":"ok"}'
    assert delays == [2.0]
    assert [call.error_category for call in client.calls] == ["rate_limited", None]


def test_groq_does_not_retry_daily_quota_exhaustion():
    class Limited(Exception):
        status_code = 429
        response = SimpleNamespace(status_code=429, headers={
            "retry-after": "86400", "x-ratelimit-remaining-requests": "0",
            "x-ratelimit-reset-requests": "1d"})

    attempts = []
    def fail(**_):
        attempts.append(1)
        _raise(Limited("private"))

    client = make_client(fail)
    with pytest.raises(GroqRequestError) as failure:
        client.complete("s", "u")
    assert failure.value.category == "quota_exhausted"
    assert len(attempts) == len(client.calls) == 1


def test_groq_rejects_reported_nonzero_cost():
    client = make_client(lambda **_: ok_response(cost=0.0001))
    with pytest.raises(GroqRequestError, match="nonzero_cost"):
        client.complete("s", "u")
    assert len(client.calls) == 1
    assert not client.calls[0].success


def _raise(error):
    raise error
