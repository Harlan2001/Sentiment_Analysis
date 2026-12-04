from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers.strategy_research import router


def client() -> TestClient:
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def test_capability_and_preflight_routes_return_business_rejection():
    with client() as test_client:
        listing = test_client.get("/sapi/research/strategies/capabilities")
        response = test_client.post(
            "/sapi/research/strategies/preflight",
            json={"instrument_code": "FCT_T_MAIN", "execution_class": "formal"},
        )

    assert listing.status_code == 200
    assert len(listing.json()["data"]["items"]) >= 10
    assert response.status_code == 200
    assert response.json()["data"]["allowed"] is False
    assert response.json()["data"]["business_status"] == "capability_rejected"
    assert response.json()["data"]["downstream_action"] is None


def test_sandbox_policy_never_falls_back_to_local_unrestricted_execution():
    with client() as test_client:
        response = test_client.get("/sapi/research/strategies/sandbox-policy")

    policy = response.json()["data"]
    assert policy["generated_code_untrusted"] is True
    assert policy["filesystem"] == "deny"
    assert policy["environment_variables"] == "deny"
    assert policy["network_default"] == "deny"
    assert "unrestricted" not in policy["allowed_network_profiles"]


def test_assessment_route_rejects_zero_trade_without_reason():
    with client() as test_client:
        response = test_client.post(
            "/sapi/research/strategies/backtest-results/assess",
            json={
                "instrument_code": "FCT_T_MAIN",
                "execution_class": "experimental",
                "evidence": {
                    "instrument_code": "FCT_T_MAIN",
                    "data_snapshot_version": "fixture-v1",
                    "trade_count": 0,
                    "order_count": 0,
                },
            },
        )

    assert response.status_code == 422
