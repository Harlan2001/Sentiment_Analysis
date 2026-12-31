import json
from types import SimpleNamespace

import httpx
import pytest

from backend.common import llm_logger
from backend.common.usage_audit import build_audit, endpoint_fingerprint, observation


def test_failed_provider_usage_and_header_id_are_preserved_without_body():
    response = httpx.Response(
        429,
        headers={"x-request-id": "provider-123"},
        json={
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120},
            "prompt": "never-store-this",
        },
    )
    seen = observation(error=SimpleNamespace(response=response))
    assert seen["tokens"] == (100, 20, 120)
    assert seen["provider_request_id"] == "provider-123"
    assert "never-store-this" not in json.dumps(seen)


def test_completion_id_is_never_promoted_to_provider_request_id():
    result = build_audit(
        observation(response=SimpleNamespace(id="chatcmpl-not-a-header")),
        known=False,
    )
    assert result["provider_request_id"] is None
    assert result["provider_response_id"] == "chatcmpl-not-a-header"
    assert result["estimated_amount"] is None and result["billed_amount"] is None
    assert result["usage_status"] == "unknown"


def test_usage_keeps_endpoint_identity_without_inventing_charges():
    endpoint = "https://unit.invalid/v1"
    result = build_audit(observation(), known=True, endpoint=endpoint)
    assert result["endpoint_fingerprint"] == endpoint_fingerprint(endpoint)
    assert result["usage_status"] == "known"
    assert result["estimate_status"] == "not_estimated"
    assert result["price_snapshot"] is None
    assert result["estimated_amount"] is None
    assert result["billed_amount"] is None


def test_endpoint_fingerprint_does_not_include_credentials_or_query():
    assert endpoint_fingerprint(
        "https://user:secret@unit.invalid/v1?key=secret"
    ) == endpoint_fingerprint("https://unit.invalid/v1")


def test_usage_unknown_is_distinct_from_known_zero():
    assert observation(response=SimpleNamespace(usage=None))["usage_known"] is False
    assert (
        observation(
            response={"usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}
        )["usage_known"]
        is True
    )


def test_token_overview_is_fresh_and_does_not_write_cache(monkeypatch):
    from backend.routers import dashboard

    monkeypatch.setattr(dashboard, "read_cache", lambda *a: {"today_tokens": 120})

    def forbidden(*a, **k):
        raise AssertionError("read endpoint must not write persistent cache")

    monkeypatch.setattr(dashboard, "write_cache", forbidden)
    monkeypatch.setattr(dashboard, "get_token_overview", lambda **k: {"today_tokens": 150})
    assert dashboard.token_overview(_a=True)["today_tokens"] == 150


def test_provider_error_body_is_only_parsed_once(monkeypatch):
    calls = []
    writes = []

    def read_body():
        calls.append(1)
        return {"usage": {"prompt_tokens": 5, "completion_tokens": 2}}

    response = SimpleNamespace(status_code=429, headers={}, json=read_body)
    monkeypatch.setattr(llm_logger, "execute_update", lambda sql, params: writes.append(params))
    llm_logger.log_llm_usage(
        call_source="analysis",
        model_name="unit",
        success=False,
        error=SimpleNamespace(response=response),
    )
    assert calls == [1]
    assert len(writes) == 1
    assert writes[0][5:8] == (5, 2, 7)
    assert json.loads(writes[0][-1])["provider_http_status"] == 429


@pytest.mark.parametrize(
    ("prompt", "completion", "total", "expected", "known"),
    [
        (20, 3, None, (20, 3, 23), "known"),
        (0, 0, 0, (0, 0, 0), "known"),
        (True, 4, None, (0, 4, 4), "unknown"),
        (5, -1, 4, (5, 0, 5), "unknown"),
        (5, 6, 99, (5, 6, 11), "unknown"),
    ],
)
def test_explicit_token_counts_are_sanitized(monkeypatch, prompt, completion, total, expected, known):
    writes = []
    monkeypatch.setattr(llm_logger, "execute_update", lambda sql, params: writes.append(params))
    llm_logger.log_llm_usage(
        call_source="unit",
        model_name="test",
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=total,
    )
    assert writes[0][5:8] == expected
    assert json.loads(writes[0][-1])["usage_status"] == known
