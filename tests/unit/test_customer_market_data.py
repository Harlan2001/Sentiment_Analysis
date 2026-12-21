from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import FastAPI
from pydantic import ValidationError

from backend.market_data.adapters import (
    CustomerConfig,
    CustomerHTTPAdapter,
    FixedSampleAdapter,
    load_customer_config,
)
from backend.market_data.contracts import MATRIX, Observation, ValidationSnapshot
from backend.routers.market_data import router

CUTOFF = datetime(2026, 12, 15, tzinfo=timezone.utc)


def observation(**overrides):
    return {"asset_scope": "cn_gov_bond", "instrument_id": "CN_GB_2Y", "metric": "yield",
            "dataset_kind": "curve_yield", "value": 2, "unit": "percent",
            "observed_at": "2026-12-11T00:00:00+08:00", "available_at": "2026-12-11T18:00:00+08:00",
            "available_at_basis": "client_recorded_at", "source": "contract_fixture",
            "source_version": "test-v1", "retrieved_at": "2026-12-14T18:00:00+08:00",
            "quality_status": "available", **overrides}


def snapshot(**overrides):
    return ValidationSnapshot(snapshot_key="unit-fixture", validation_cutoff_at=CUTOFF,
        observation_anchor_date="2026-12-11", records=[observation()], **overrides)


def adapter(handler=None, **config):
    cfg = CustomerConfig(url="https://customer.invalid/market", source="contract_fixture", auth_mode="none", **config)
    return CustomerHTTPAdapter(cfg, transport=httpx.MockTransport(handler or (lambda _: httpx.Response(200, json={"records": [observation()]}))))


@pytest.mark.parametrize("overrides", [
    {"observed_at": "2026-12-11"}, {"available_at": "2026-12-10T00:00:00Z"},
    {"value": float("nan")}, {"value": None}, {"value": 101}, {"unit": "ratio"},
    {"instrument_id": "UST_2Y"},
    {"available_at_basis": "first_seen_at_retrieval"},
    {"asset_scope": "credit_bond", "instrument_id": "AAA_MTN_1Y"},
    {"asset_scope": "cn_treasury_futures", "instrument_id": "FUT_T", "dataset_kind": "member_positions", "metric": "close", "unit": "price_per_100_face"},
])
def test_observation_rejects_invalid_units_times_and_semantics(overrides):
    with pytest.raises(ValidationError):
        Observation.model_validate(observation(**overrides))


@pytest.mark.parametrize("options", [
    {"url": "http://customer.invalid/market"}, {"url": "https://user:secret@customer.invalid/market"},
    {"url": "https://customer.invalid/market?token=secret"}, {"api_key_header": "Host"},
    {"timeout_seconds": 31}, {"static_fields": {"value": 9}},
    {"field_map": {"value": "eval()"}}, {"credential_env": "secret literal"},
])
def test_config_rejects_insecure_or_implicit_data_transforms(options):
    with pytest.raises(ValidationError):
        CustomerConfig.model_validate({"url": "https://customer.invalid/market", "source": "unit", **options})


def test_fixed_snapshot_coverage_does_not_promote_training_or_member_positions():
    reply = FixedSampleAdapter(snapshot()).read()
    assert reply.state == "partial" and len(reply.coverage) == 16
    assert sum(r["sample_count"] for r in reply.coverage) == 1
    assert all(not r["formal_training_qualified"] for r in reply.coverage)
    assert MATRIX["us_treasury"] == ("UST_2Y", "UST_5Y", "UST_10Y", "UST_30Y")


def test_snapshot_rejects_duplicate_and_post_cutoff_records():
    base = snapshot().model_dump()
    for rows in [[observation(), observation()], [observation(retrieved_at="2027-01-01T00:00:00Z")]]:
        with pytest.raises(ValidationError):
            ValidationSnapshot.model_validate({**base, "records": rows})


def test_customer_success_mapping_version_and_retrieved_at_are_explicit():
    raw = observation()
    raw["quote"] = {"number": raw.pop("value")}
    raw["instrument_id"] = "customer-2y"
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"data": {"rows": [raw]}})
    reply = adapter(handler, records_path="data.rows", field_map={"value": "quote.number"},
                    instrument_map={"customer-2y": "CN_GB_2Y"}).read(cutoff=CUTOFF, limit=1)
    assert reply.state == "available" and reply.records[0].value == 2
    assert reply.records[0].retrieved_at >= CUTOFF
    assert len(requests) == 1 and requests[0].url.params["limit"] == "1"


@pytest.mark.parametrize("status,state", [(401, "unauthorized"), (403, "forbidden"), (500, "connection_error"), (302, "connection_error")])
def test_http_error_states_do_not_echo_response_or_retry(status, state):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(status, text="secret customer error", headers={"Location": "https://elsewhere.invalid"})
    reply = adapter(handler).read(cutoff=CUTOFF)
    assert reply.state == state and len(calls) == 1
    assert "secret" not in reply.model_dump_json()


@pytest.mark.parametrize("error,state", [(httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "connection_error")])
def test_transport_errors_are_safe_and_do_not_retry(error, state):
    def handler(request):
        raise error("credential-like detail must not be returned", request=request)
    reply = adapter(handler).read(cutoff=CUTOFF)
    assert reply.state == state and "credential" not in reply.message


@pytest.mark.parametrize("body,state", [
    ({"wrong": []}, "missing_fields"), ({"records": [{}]}, "missing_fields"),
    ({"records": [observation(value="not-a-number")]}, "invalid_data"),
    ({"records": [observation(), observation()]}, "invalid_data"),
    ({"records": [observation(available_at="2026-12-16T00:00:00Z")]}, "invalid_data"),
])
def test_quality_failures_reject_whole_batch(body, state):
    reply = adapter(lambda _: httpx.Response(200, json=body)).read(cutoff=CUTOFF)
    assert reply.state == state and not reply.records


def test_response_size_and_explicit_field_mapping_fail_closed():
    reply = adapter(lambda _: httpx.Response(200, content=b"x" * 2048), max_response_bytes=1024).read(cutoff=CUTOFF)
    assert reply.state == "invalid_data"
    reply = adapter(field_map={"value": "missing.value"}).read(cutoff=CUTOFF)
    assert reply.state == "missing_fields"


@pytest.mark.parametrize("mode", ["bearer", "api_key", "basic"])
def test_authentication_uses_environment_and_never_response(mode, monkeypatch):
    monkeypatch.setenv("CUSTOMER_MARKET_TOKEN", "unit-secret")
    monkeypatch.setenv("CUSTOMER_MARKET_USERNAME", "unit-user")
    observed = []
    cfg = CustomerConfig(url="https://customer.invalid/market", source="unit", auth_mode=mode)
    def handler(request):
        observed.append(dict(request.headers))
        return httpx.Response(200, json={"records": [observation()]})
    reply = CustomerHTTPAdapter(cfg, transport=httpx.MockTransport(handler)).read(cutoff=CUTOFF)
    assert reply.state == "available" and "unit-secret" not in reply.model_dump_json()
    assert observed[0].get("authorization") or observed[0].get("x-api-key")


def test_missing_credentials_and_config_file_states(monkeypatch, tmp_path):
    monkeypatch.delenv("CUSTOMER_MARKET_TOKEN", raising=False)
    cfg = CustomerConfig(url="https://customer.invalid/market", source="unit")
    assert CustomerHTTPAdapter(cfg).read(cutoff=CUTOFF).state == "configuration_error"
    monkeypatch.delenv("CUSTOMER_MARKET_CONFIG_FILE", raising=False)
    assert load_customer_config() is None
    path = tmp_path / "config.json"
    path.write_text(cfg.model_dump_json(), encoding="utf-8")
    monkeypatch.setenv("CUSTOMER_MARKET_CONFIG_FILE", str(path))
    assert load_customer_config().source == "unit"


def test_future_ohlc_cross_field_quality():
    fields = dict(asset_scope="cn_treasury_futures", instrument_id="FUT_T", dataset_kind="futures_price",
                  unit="price_per_100_face", contract="T2703")
    rows = [observation(metric=k, value=v, **fields) for k, v in [("high", 100), ("close", 101)]]
    reply = adapter(lambda _: httpx.Response(200, json={"records": rows})).read(cutoff=CUTOFF)
    assert reply.state == "invalid_data"


def test_first_seen_snapshot_can_be_read_again_without_claiming_historical_availability():
    raw = observation(available_at_basis="first_seen_at_retrieval", quality_status="validation_only")
    reply = adapter(lambda _: httpx.Response(200, json={"records": [raw]})).read(cutoff=CUTOFF)
    assert reply.state == "available" and reply.records[0].quality_status == "validation_only"
    assert reply.records[0].available_at < reply.records[0].retrieved_at


def test_explicit_missing_value_is_partial_and_source_links_cannot_echo_credentials():
    raw = observation(value=None, quality_status="missing")
    assert adapter(lambda _: httpx.Response(200, json={"records": [raw]})).read(cutoff=CUTOFF).state == "partial"
    with pytest.raises(ValidationError):
        Observation.model_validate(observation(source_url="https://customer.invalid/source?token=secret"))


def test_snapshot_production_write_is_refused_before_insert():
    from backend.repositories.market_snapshot_repository import MarketSnapshotRepository

    cur = MagicMock()
    cur.__enter__.return_value = cur
    cur.fetchone.return_value = {"db": "Sentiment_analysis"}
    conn = MagicMock()
    conn.cursor.return_value = cur
    context = MagicMock()
    context.__enter__.return_value = conn
    repo = MarketSnapshotRepository()
    repo._connection = lambda: context
    with pytest.raises(ValueError):
        repo.save_test_snapshot(snapshot())
    assert cur.execute.call_args_list[0].args == ("SELECT DATABASE() AS db",)
    assert cur.execute.call_count == 1


@pytest.mark.asyncio
async def test_configured_routes_and_fixed_adapter_use_the_same_contract(monkeypatch):
    import backend.routers.market_data as routes

    configured = adapter()
    monkeypatch.setattr(routes, "_customer", lambda: (configured, None))
    monkeypatch.setattr(routes.MarketSnapshotRepository, "get", lambda self, key: snapshot())
    app = FastAPI()
    app.include_router(router)
    @app.middleware("http")
    async def identity(request, call_next):
        request.state.is_admin = True
        return await call_next(request)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://unit") as client:
        assert (await client.post("/sapi/research/market-data/connection-test")).json()["data"]["state"] == "available"
        body = (await client.get("/sapi/research/market-data/observations?mode=snapshot&asset_scope=cn_gov_bond&limit=1")).json()["data"]
        assert body["records"][0]["instrument_id"] == "CN_GB_2Y"
        assert body["validation_cutoff_at"]
    monkeypatch.setattr(routes.MarketSnapshotRepository, "get", lambda self, key: None)
    assert routes.data_observations(mode="snapshot", asset_scope=None, limit=1)["data"].state == "not_found"


@pytest.mark.asyncio
async def test_routes_unconfigured_contract_and_admin_boundary(monkeypatch):
    monkeypatch.delenv("CUSTOMER_MARKET_CONFIG_FILE", raising=False)
    app = FastAPI()
    app.include_router(router)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://unit") as client:
        status = (await client.get("/sapi/research/market-data/status")).json()["data"]
        assert status["state"] == "not_configured" and not status["connection_tested"]
        result = await client.post("/sapi/research/market-data/connection-test")
        assert result.status_code == 403
        body = (await client.get("/sapi/research/market-data/observations")).json()["data"]
        assert body["state"] == "not_configured"
        assert (await client.get("/sapi/research/market-data/contract")).json()["data"]["max_records"] == 200
        assert (await client.get("/sapi/research/market-data/observations?asset_scope=wrong")).status_code == 422


def test_treasury_source_retains_five_year_column(monkeypatch):
    from backend.tools import treasury_source

    class Response:
        text = "Date,2 Yr,5 Yr,10 Yr,30 Yr\n12/11/2026,4.74,4.73,4.88,5.26\n"
        def raise_for_status(self):
            pass
    monkeypatch.setattr(treasury_source.requests, "get", lambda *a, **k: Response())
    records = treasury_source.fetch_treasury_yields(2026)
    assert next(r for r in records if r["term"] == "5Y")["value"] == 4.73
