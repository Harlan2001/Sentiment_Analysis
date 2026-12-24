from __future__ import annotations

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI, HTTPException

from backend.config.config import API_PREFIX
from backend.research.forecast.service import ForecastEngineeringService
from backend.research.instrument_catalog import CatalogNotFound
from backend.research.platform_readiness import FeatureDisabledError
from backend.research.source_binding import SourceVersionConflict
from backend.routers import (
    forecast,
    portfolio_research,
    research_market,
    source_research,
    strategy_research,
)
from tests.unit.research.test_source_binding import source_fixture
from tests.unit.research.test_source_consumers import backtest, portfolio, study_plan

BASE = f"{API_PREFIX}/research"


@pytest.fixture
async def source_client(monkeypatch):
    loader, request, manifest = source_fixture()
    data = loader.load(request)
    pin = request.model_copy(update={"expected_data_version": data.data_version})
    monkeypatch.setattr(source_research, "_loader", lambda: loader)
    monkeypatch.setattr(forecast, "SourceResearchLoader", lambda: loader)
    monkeypatch.setattr(portfolio_research, "SourceResearchLoader", lambda: loader)
    monkeypatch.setattr(strategy_research, "SourceResearchLoader", lambda: loader)
    monkeypatch.setattr(
        forecast, "_engineering_service", lambda: ForecastEngineeringService(market_service=Mock())
    )
    app = FastAPI()
    app.include_router(research_market.router)
    app.include_router(forecast.router)
    app.include_router(portfolio_research.router)
    app.include_router(strategy_research.router)

    @app.middleware("http")
    async def identity(req, call_next):
        req.state.username = "alice"
        return await call_next(req)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://unit"
    ) as client:
        yield client, loader, pin, data, manifest


async def test_preview_pin_and_revision_conflict(source_client):
    client, _, pin, data, manifest = source_client
    reply = await client.post(
        f"{BASE}/source-research/data-preview", json=pin.model_dump(mode="json")
    )
    assert (
        reply.status_code == 200
        and reply.json()["data"]["source_binding"]["data_version"] == data.data_version
    )
    assert reply.json()["data"]["source_binding"]["formal_qualification"] is False
    manifest.records[0].source_version = "new-revision"
    changed = await client.post(
        f"{BASE}/source-research/data-preview", json=pin.model_dump(mode="json")
    )
    assert changed.status_code == 409


@pytest.mark.parametrize("stage", ["event-study", "factor-study?factor_id=1"])
async def test_event_and_factor_pin_preserved_calendar_never_self_verified(
    source_client, monkeypatch, stage
):
    client, _, pin, data, _ = source_client
    repo = Mock()

    def run(plan, *, execute):
        assert not execute
        assert plan.calendars["cgb"].valuation_time_verified is False
        return {"source_binding": data.header(), "study": {"writes": 0}}

    repo.run.side_effect = run
    factory = Mock(return_value=repo)
    monkeypatch.setattr(source_research, "_study_repository", factory)
    payload = {
        "source": pin.model_dump(mode="json"),
        "plan": study_plan(data).model_dump(mode="json"),
    }
    response = await client.post(f"{BASE}/source-research/{stage}", json=payload)
    assert response.status_code == 200
    assert response.json()["data"]["source_binding"]["data_version"] == data.data_version
    assert factory.call_args.kwargs["factor_id"] == (1 if stage.startswith("factor") else None)
    payload["source"]["expected_data_version"] = None
    assert (await client.post(f"{BASE}/source-research/{stage}", json=payload)).status_code == 409


async def test_source_forecast_uses_only_bound_data_and_preserves_old_get(source_client):
    client, _, pin, data, _ = source_client
    target = "cn_gov_bond:CN_GB_10Y:yield:1D:direction"
    body = {"source": pin.model_dump(mode="json"), "target_key": target}
    result = await client.post(f"{API_PREFIX}/forecast/dataset-preview/source", json=body)
    assert result.status_code == 200
    assert result.json()["data"]["dataset"]["market_data_version"] == data.data_version
    assert result.json()["data"]["formal_qualification"] is False
    body["source"]["expected_data_version"] = "research-data:" + "0" * 64
    assert (
        await client.post(f"{API_PREFIX}/forecast/dataset-preview/source", json=body)
    ).status_code == 409
    body["source"]["expected_data_version"] = data.data_version
    body["target_key"] = "us_treasury:UST_10Y:yield:1D:direction"
    assert (
        await client.post(f"{API_PREFIX}/forecast/dataset-preview/source", json=body)
    ).status_code == 422
    old = await client.get(f"{API_PREFIX}/forecast/capabilities")
    assert old.status_code == 200 and "registry_version" in old.json()["data"]


async def test_source_forecast_admission_keeps_existing_receipt_gate(source_client, monkeypatch):
    client, _, pin, data, _ = source_client
    factory = Mock()

    def run(plan, *, execute):
        assert not execute and not plan.calendars["cgb"].valuation_time_verified
        raise ValueError("P5 must use a published current P4 receipt, not a preview")

    factory.return_value.run.side_effect = run
    monkeypatch.setattr(source_research, "SourceForecastAdmissionRepository", factory)
    reply = await client.post(
        f"{BASE}/source-research/forecast-admission",
        params={
            "target_key": "cn_gov_bond:CN_GB_10Y:yield:1D:direction",
        },
        json={
            "source": pin.model_dump(mode="json"),
            "plan": study_plan(data).model_dump(mode="json"),
        },
    )
    assert reply.status_code == 422
    assert factory.call_args.args[0].data_version == data.data_version


async def test_risk_uses_owner_scoped_contract_and_saves_bound_digest(source_client, monkeypatch):
    client, _, pin, data, _ = source_client
    stored = portfolio(data)
    repo = Mock()
    repo.get_contract.return_value = stored.model_dump(mode="json")
    repo.save_risk_run.return_value = "source-run"
    monkeypatch.setattr(portfolio_research, "_repository", lambda: repo)
    payload = {
        "portfolio_contract": stored.model_dump(mode="json"),
        "valuation_as_of": data.cutoff.isoformat(),
        "risk_parameters": [],
        "parameter_snapshot_id": "no-trusted-parameters",
        "market_sources": {"pos-1": pin.model_dump(mode="json")},
    }
    # Client holdings do not replace the stored canonical contract.
    payload["portfolio_contract"]["positions"][0]["instrument_id"] = "CLIENT-OTHER"
    result = await client.post(f"{BASE}/portfolios/p1/risk-calculations", json=payload)
    assert result.status_code == 200
    value = result.json()["data"]
    assert value["source_bindings"]["pos-1"]["data_version"] == data.data_version
    assert value["results"][0]["instrument_id"] == "CN_GB_10Y"
    assert value["results"][0]["value"] is None
    repo.get_contract.assert_called_once_with("alice", "p1")
    repo.save_risk_run.assert_called_once()
    payload["market_sources"]["pos-1"]["expected_data_version"] = "research-data:" + "0" * 64
    assert (
        await client.post(f"{BASE}/portfolios/p1/risk-calculations", json=payload)
    ).status_code == 409


async def test_risk_owner_failure_precedes_market_read(source_client, monkeypatch):
    client, _, pin, data, _ = source_client
    repo = Mock()
    repo.get_contract.side_effect = HTTPException(404, "not owned")
    monkeypatch.setattr(portfolio_research, "_repository", lambda: repo)
    loader = Mock(side_effect=AssertionError("must not read source"))
    monkeypatch.setattr(portfolio_research, "SourceResearchLoader", loader)
    result = await client.post(
        f"{BASE}/portfolios/p1/risk-calculations",
        json={
            "portfolio_contract": portfolio(data).model_dump(mode="json"),
            "valuation_as_of": data.cutoff.isoformat(),
            "risk_parameters": [],
            "parameter_snapshot_id": "none",
            "market_sources": {"pos-1": pin.model_dump(mode="json")},
        },
    )
    assert result.status_code == 404
    loader.assert_not_called()
    repo.save_risk_run.assert_not_called()


async def test_backtest_source_optin_conflict_and_default_compatibility(source_client):
    client, _, pin, data, _ = source_client
    evidence = backtest(data)
    payload = {
        "instrument_code": "CN_GB_10Y",
        "execution_class": "formal",
        "evidence": evidence.model_dump(mode="json"),
    }
    old = await client.post(f"{BASE}/strategies/backtest-results/assess", json=payload)
    assert old.status_code == 200 and "source_binding" not in old.json()["data"]
    payload["market_source"] = pin.model_dump(mode="json")
    result = await client.post(f"{BASE}/strategies/backtest-results/assess", json=payload)
    assert result.status_code == 200
    assert result.json()["data"]["source_binding"]["data_version"] == data.data_version
    assert result.json()["data"]["formal_result"] is False
    payload["market_source"]["expected_data_version"] = "research-data:" + "0" * 64
    assert (
        await client.post(f"{BASE}/strategies/backtest-results/assess", json=payload)
    ).status_code == 409
    payload["market_source"]["expected_data_version"] = data.data_version
    payload["evidence"]["data_snapshot_version"] = "other-snapshot"
    assert (
        await client.post(f"{BASE}/strategies/backtest-results/assess", json=payload)
    ).status_code == 422


@pytest.mark.parametrize(
    "error,status",
    [
        (SourceVersionConflict("secret"), 409),
        (FeatureDisabledError("secret"), 503),
        (ValueError("secret"), 422),
        (RuntimeError("secret"), 503),
        (CatalogNotFound("secret"), 404),
    ],
)
async def test_source_errors_are_sanitized(source_client, monkeypatch, error, status):
    client, _, pin, _, _ = source_client
    monkeypatch.setattr(
        source_research, "_loader", lambda: SimpleNamespace(load=Mock(side_effect=error))
    )
    result = await client.post(
        f"{BASE}/source-research/data-preview", json=pin.model_dump(mode="json")
    )
    assert result.status_code == status and "secret" not in result.text


async def test_source_request_cannot_supply_marks_or_approved_signals(source_client):
    client, _, pin, _, _ = source_client
    result = await client.post(
        f"{BASE}/source-research/data-preview",
        json={**pin.model_dump(mode="json"), "approved": True, "marks": []},
    )
    assert result.status_code == 422


async def test_unqualified_preview_does_not_claim_research_ready(source_client):
    client, _, pin, _, manifest = source_client
    manifest.records[0].quality_issues = ["unverified-history"]
    body = pin.model_dump(mode="json")
    body["expected_data_version"] = None
    result = await client.post(f"{BASE}/source-research/data-preview", json=body)
    assert result.status_code == 200
    assert result.json()["data"]["status"] == "研究数据条件尚待补齐"


async def test_study_plan_cutoff_and_size_are_checked_before_source_read(
    source_client, monkeypatch
):
    client, _, pin, data, _ = source_client
    loader = Mock(side_effect=AssertionError("no read"))
    monkeypatch.setattr(source_research, "_loader", loader)
    plan = study_plan(data).model_dump(mode="json")
    plan["validation_cutoff_at"] = "2026-12-01T00:00:00Z"
    body = {"source": pin.model_dump(mode="json"), "plan": plan}
    assert (await client.post(f"{BASE}/source-research/event-study", json=body)).status_code == 422
    plan["validation_cutoff_at"] = data.cutoff.isoformat()
    first = datetime.fromisoformat(plan["calendars"]["cgb"]["marks"][0])
    plan["calendars"]["cgb"]["marks"] = [
        (first + timedelta(days=i)).isoformat() for i in range(401)
    ]
    assert (await client.post(f"{BASE}/source-research/event-study", json=body)).status_code == 422
    loader.assert_not_called()
