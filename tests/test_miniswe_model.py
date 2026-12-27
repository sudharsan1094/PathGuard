from __future__ import annotations

import importlib
from types import SimpleNamespace

import litellm
import pytest
from minisweagent.exceptions import FormatError
from minisweagent.models.litellm_model import LitellmModel
from tenacity import wait_none


def _response(*, tool_calls=True, arguments='{"command":"echo test"}'):
    calls = []
    if tool_calls:
        calls.append(SimpleNamespace(
            id="call-1",
            function=SimpleNamespace(name="bash", arguments=arguments),
        ))
    message = SimpleNamespace(
        role="assistant",
        content=None,
        tool_calls=calls,
        model_dump=lambda: {"role": "assistant", "content": None, "tool_calls": calls},
    )
    response = SimpleNamespace(
        choices=[SimpleNamespace(message=message, finish_reason="tool_calls" if tool_calls else "stop")],
        model_dump=lambda **_kwargs: {"choices": []},
    )
    return response


def _model(monkeypatch):
    model = LitellmModel(
        model_name="gemini/test-model",
        model_kwargs={"tool_choice": "required"},
    )
    monkeypatch.setattr(model, "_calculate_cost", lambda _response: {"cost": 0.01})
    return model


def test_gemini_required_tool_choice_parses_valid_bash_call(monkeypatch):
    received = {}
    monkeypatch.setattr(litellm, "completion", lambda **kwargs: received.update(kwargs) or _response())
    result = _model(monkeypatch).query([{"role": "user", "content": "inspect"}])
    assert received["tool_choice"] == "required"
    assert result["extra"]["actions"][0]["command"] == "echo test"


@pytest.mark.parametrize("response", [_response(tool_calls=False), _response(arguments="not-json")])
def test_malformed_or_text_only_model_response_remains_rejected(monkeypatch, response):
    calls = 0

    def complete(**_kwargs):
        nonlocal calls
        calls += 1
        return response

    monkeypatch.setattr(litellm, "completion", complete)
    with pytest.raises(FormatError):
        _model(monkeypatch).query([{"role": "user", "content": "inspect"}])
    assert calls == 1


def test_transient_provider_error_retries_then_succeeds(monkeypatch):
    retry_module = importlib.import_module("minisweagent.models.utils.retry")
    monkeypatch.setattr(retry_module, "wait_exponential", lambda **_kwargs: wait_none())
    monkeypatch.setenv("MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT", "2")
    calls = 0

    def complete(**_kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise TimeoutError("temporary provider timeout")
        return _response()

    monkeypatch.setattr(litellm, "completion", complete)
    result = _model(monkeypatch).query([{"role": "user", "content": "inspect"}])
    assert calls == 2
    assert result["extra"]["actions"][0]["command"] == "echo test"


def test_transient_provider_error_surfaces_after_retries_exhaust(monkeypatch):
    retry_module = importlib.import_module("minisweagent.models.utils.retry")
    monkeypatch.setattr(retry_module, "wait_exponential", lambda **_kwargs: wait_none())
    monkeypatch.setenv("MSWEA_MODEL_RETRY_STOP_AFTER_ATTEMPT", "2")
    calls = 0

    def complete(**_kwargs):
        nonlocal calls
        calls += 1
        raise TimeoutError("provider remains unavailable")

    monkeypatch.setattr(litellm, "completion", complete)
    with pytest.raises(TimeoutError, match="provider remains unavailable"):
        _model(monkeypatch).query([{"role": "user", "content": "inspect"}])
    assert calls == 2
