import json
from types import SimpleNamespace

import httpx
import pytest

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
        provider_model="m",
        tokens=(0, 0),
        known=False,
        response=SimpleNamespace(id="chatcmpl-not-a-header"),
    )
    assert result["provider_request_id"] is None
    assert result["provider_response_id"] == "chatcmpl-not-a-header"
    assert result["estimated_amount"] is None and result["billed_amount"] is None
    assert result["usage_status"] == "unknown"


def test_price_snapshot_is_exact_model_endpoint_and_not_an_invoice(monkeypatch):
    endpoint = "https://unit.invalid/v1"
    price = {
        "provider_model": "m",
        "endpoint_fingerprint": endpoint_fingerprint(endpoint),
        "version": "development_test-v1",
        "currency": "CNY",
        "source": "development_test",
        "input_per_million": "2",
        "output_per_million": "8",
    }
    monkeypatch.setenv("LLM_USAGE_PRICES_JSON", json.dumps([price]))
    result = build_audit(provider_model="m", tokens=(100, 20), known=True, endpoint=endpoint)
    assert result["estimated_amount"] == "0.00036"
    assert result["billed_amount"] is None
    price["input_per_million"] = "999"
    assert result["price_snapshot"]["input_per_million"] == "2"
    assert (
        build_audit(provider_model="other", tokens=(100, 20), known=True, endpoint=endpoint)[
            "estimated_amount"
        ]
        is None
    )


@pytest.mark.parametrize("value", ["NaN", "-1", "Infinity"])
def test_invalid_prices_never_produce_amount(monkeypatch, value):
    monkeypatch.setenv(
        "LLM_USAGE_PRICES_JSON",
        json.dumps(
            [
                {
                    "provider_model": "m",
                    "endpoint_fingerprint": endpoint_fingerprint("https://unit.invalid"),
                    "version": "development_test",
                    "currency": "CNY",
                    "source": "development_test",
                    "input_per_million": value,
                    "output_per_million": "2",
                }
            ]
        ),
    )
    result = build_audit(
        provider_model="m", tokens=(100, 20), known=True, endpoint="https://unit.invalid"
    )
    assert result["estimate_status"] == "invalid_price_configuration"
    assert result["estimated_amount"] is None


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
