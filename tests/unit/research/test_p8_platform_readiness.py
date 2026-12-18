from __future__ import annotations

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.research.market_service import MarketDataService
from backend.research.platform_readiness import (
    FeatureDisabledError,
    capability_matrix,
    feature_decision,
    readiness_report,
    route_feature,
)
from backend.routers import platform_readiness as readiness_router


def test_runtime_flag_can_disable_but_cannot_promote_business_gates(monkeypatch):
    matrix = capability_matrix()
    assert matrix["summary"]["formal_backtest_instruments"] == 0
    assert matrix["summary"]["formal_forecast_targets"] == 0
    cgb = next(item for item in matrix["assets"] if item["asset_scope"] == "cn_gov_bond")
    assert cgb["strategy"]["registered"] >= 2

    monkeypatch.setenv("P8_ASSET_UST_ENABLED", "false")
    decision = feature_decision("market_data", "ust")
    assert decision.allowed is False
    assert decision.business_status == "operationally_disabled"
    assert "美债" in decision.reasons[0]
    assert capability_matrix()["summary"]["formal_backtest_instruments"] == 0


def test_market_snapshot_stops_before_repository_access_when_asset_is_isolated(monkeypatch):
    monkeypatch.setenv("P8_ASSET_CREDIT_ENABLED", "false")
    service = MarketDataService.__new__(MarketDataService)
    with pytest.raises(FeatureDisabledError, match="信用债"):
        service.snapshot("credit")


def test_readiness_degrades_without_external_probe_or_secret_details():
    report = readiness_report(lambda: {"status": "unavailable", "latency_ms": 1.2, "error_type": "TimeoutError"})
    assert report["liveness"] == "ok"
    assert report["readiness"] == "degraded"
    assert report["external_probe_performed"] is False
    assert report["external_llm"]["allowed"] is False
    assert report["formal_backtest_instruments"] == 0
    assert "password" not in str(report).lower()


def test_readiness_route_uses_standard_response_envelope(monkeypatch):
    monkeypatch.setattr(
        readiness_router,
        "readiness_report",
        lambda: {"liveness": "ok", "readiness": "ready", "external_probe_performed": False},
    )
    app = FastAPI()
    app.include_router(readiness_router.router)
    with TestClient(app) as client:
        response = client.get("/sapi/research/platform/readiness")
    assert response.status_code == 200
    assert response.json()["data"]["liveness"] == "ok"


def test_unknown_feature_is_a_business_rejection_not_an_exception():
    decision = feature_decision("not_registered")
    assert decision.allowed is False
    assert decision.business_status == "unknown_feature"
    invalid_asset = feature_decision("market_data", "not_an_asset")
    assert invalid_asset.allowed is False
    assert invalid_asset.business_status == "unknown_asset"


def test_only_p8_research_route_families_are_mapped_to_kill_switches():
    assert route_feature("/sapi/research-factors/r-1") == "factor_research"
    assert route_feature("/sapi/research/strategies/preflight") == "strategy_research"
    assert route_feature("/sapi/research/platform/readiness") is None
    assert route_feature("/sapi/news/1") is None
    assert route_feature("/sapi/forecasting") is None
    assert route_feature("/sapi/research/market-data/snapshot") == "market_data"


def test_legacy_dream_flag_does_not_replace_separate_paid_approval(monkeypatch):
    monkeypatch.setenv('P8_DREAM_STRATEGY_APPROVED', 'true')
    monkeypatch.setenv('P7_PAID_EXECUTION_APPROVAL_REFERENCE', '')
    assert not feature_decision('dream_strategy_execution').allowed
