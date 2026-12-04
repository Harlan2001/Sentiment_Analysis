from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.config.config import API_PREFIX
from backend.routers import workbench_home
from backend.workbench_home_service import HomeOverviewService


def test_home_overview_aggregates_public_sections_without_personal_data():
    service = HomeOverviewService(
        market_loader=lambda: {"assets": {"cn_gov_bond": {"quality": "fresh"}}},
        news_loader=lambda: {"items": [{"id": 7}], "total": 1},
        rankings_loader=lambda: {"hot_factors": [{"id": 42}]},
        forecast_loader=lambda: {"date": "2026-12-01", "text": "已有报告"},
    )

    result = service.overview()

    assert result["contract_version"] == "home-overview-v1"
    assert set(result["sections"]) == {
        "market_snapshot",
        "top_news",
        "research_rankings",
        "forecast_summary",
    }
    assert all(item["status"] == "available" for item in result["sections"].values())
    assert result["personal_data"]["included"] is False


def test_home_overview_isolates_one_section_failure_and_marks_missing_report_empty():
    def broken_market():
        raise RuntimeError("database unavailable")

    service = HomeOverviewService(
        market_loader=broken_market,
        news_loader=lambda: {"items": []},
        rankings_loader=lambda: {},
        forecast_loader=lambda: None,
    )

    result = service.overview()

    assert result["sections"]["market_snapshot"] == {
        "status": "error",
        "data": None,
        "error_code": "RuntimeError",
    }
    assert result["sections"]["top_news"]["status"] == "available"
    assert result["sections"]["forecast_summary"]["status"] == "empty"


def test_home_overview_route_is_public_and_returns_service_contract(monkeypatch):
    service = HomeOverviewService(
        market_loader=lambda: {},
        news_loader=lambda: {},
        rankings_loader=lambda: {},
        forecast_loader=lambda: None,
    )
    monkeypatch.setattr(workbench_home, "_overview_service", lambda: service)
    app = FastAPI()
    app.include_router(workbench_home.router)

    response = TestClient(app).get(f"{API_PREFIX}/workbench/home/overview")

    assert response.status_code == 200
    assert response.json()["data"]["contract_version"] == "home-overview-v1"
    assert response.json()["data"]["personal_data"]["included"] is False
