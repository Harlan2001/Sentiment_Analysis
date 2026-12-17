from __future__ import annotations

import pytest
from fastapi import HTTPException

from backend.research.historical_research import StudyObservation
from backend.research.market_service import MarketDataService
from backend.routers import research_market
from tests.unit.research.test_market_service import service


def install_service(monkeypatch) -> None:
    fake: MarketDataService = service()
    monkeypatch.setattr(research_market, "_service", lambda: fake)


def test_assets_and_market_contract_routes(monkeypatch):
    install_service(monkeypatch)

    assets = research_market.list_assets()
    market = research_market.asset_market("us_treasury", selector="10Y", limit=2)

    assert len(assets["data"]["assets"]) == 4
    assert market["data"].asset_scope == "us_treasury"
    assert market["data"].instruments[0].selector == "10Y"


def test_invalid_asset_or_selector_returns_404(monkeypatch):
    install_service(monkeypatch)

    with pytest.raises(HTTPException) as unknown:
        research_market.asset_market("unknown", selector=None, limit=60)
    with pytest.raises(HTTPException) as invalid_selector:
        research_market.asset_market("us_treasury", selector="4Y", limit=60)

    assert unknown.value.status_code == 404
    assert invalid_selector.value.status_code == 404


def test_market_performance_route_keeps_result_type_separate(monkeypatch):
    install_service(monkeypatch)

    result = research_market.asset_performance("cgb", selector="10Y", horizon="1D")

    assert result["data"]["result_type"] == "market_performance"
    assert result["data"]["items"][0].target_metric == "yield_change"


def test_event_study_and_correlation_routes_keep_result_types_separate():
    study = research_market.event_study(
        research_market.EventStudyRequest(
            observations=[
                StudyObservation(sample_id="1", move=1, expected_direction=1),
                StudyObservation(sample_id="2", move=-1, expected_direction=-1),
            ],
            minimum_samples=2,
        )
    )
    correlation = research_market.historical_correlation(
        research_market.CorrelationRequest(
            pairs=[
                research_market.CorrelationPair(x=1, y=2),
                research_market.CorrelationPair(x=2, y=4),
            ],
            minimum_samples=2,
        )
    )

    assert study["data"].result_type == "event_study"
    assert study["data"].eligibility_state == "unverified_input"
    assert correlation["data"].result_type == "historical_correlation"
