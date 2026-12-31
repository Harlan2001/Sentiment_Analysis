from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.research.platform_readiness import (
    RESEARCH_FEATURES,
    capability_matrix,
    feature_decision,
    readiness_report,
)
from backend.routers import platform_readiness as readiness_router


def test_registered_research_features_are_open_without_promoting_business_gates():
    matrix = capability_matrix()
    assert matrix["summary"]["formal_backtest_instruments"] == 0
    assert matrix["summary"]["formal_forecast_targets"] == 0
    cgb = next(item for item in matrix["assets"] if item["asset_scope"] == "cn_gov_bond")
    assert cgb["strategy"]["registered"] >= 2

    assert len(matrix["assets"]) == 4
    assert len(RESEARCH_FEATURES) == 6
    for asset in matrix["assets"]:
        for feature in RESEARCH_FEATURES:
            decision = feature_decision(feature, asset["short_code"])
            assert decision.allowed and decision.business_status == "available"
            assert decision.asset_scope == asset["asset_scope"]


def test_readiness_degrades_without_external_probe_or_secret_details():
    report = readiness_report(lambda: {"status": "unavailable", "latency_ms": 1.2, "error_type": "TimeoutError"})
    assert report["liveness"] == "ok"
    assert report["readiness"] == "degraded"
    assert report["external_probe_performed"] is False
    assert report["external_llm"]["allowed"] is True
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
    assert not feature_decision("market_data", "").allowed


def test_llm_and_dream_execution_are_available_without_approval():
    decision = feature_decision("dream_strategy_execution")
    assert decision.allowed and decision.business_status == "available"
    assert decision.reasons == []
    report = readiness_report(lambda: {"status": "ready"})
    assert report["dream_strategy_execution"]["allowed"]
    assert report["external_llm"]["allowed"]
    assert all("LLM" not in message and "Dream" not in message for message in report["blockers"])
