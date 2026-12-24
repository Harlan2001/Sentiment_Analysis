from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import Mock

import httpx
import pytest
from fastapi import FastAPI

from backend.config.config import API_PREFIX
from backend.market_data.contracts import DataReply
from backend.research.daily_chart import DailyChartService
from backend.research.history_reader import BoundedHistoryReader
from backend.routers import market_data, research_market
from tests.unit.research.test_source_reader import observation, snapshot

BASE = f"{API_PREFIX}/research"
QUERY = {
    "source_mode": "snapshot",
    "snapshot_key": "b02-test",
    "selector": "T",
    "metric": "ohlc",
    "contract": "T2703",
    "start": "2026-01-01",
    "end": "2026-01-05",
    "as_of": "2026-01-10T00:00:00Z",
}


@pytest.fixture
async def chart_client(monkeypatch):
    records = [
        observation(
            asset_scope="cn_treasury_futures",
            instrument_id="FUT_T",
            dataset_kind="futures_price",
            metric=m,
            value=v,
            unit="price_per_100_face",
            contract="T2703",
        )
        for m, v in [("open", 100), ("high", 102), ("low", 99), ("close", 101)]
    ]
    repo, customer = Mock(), Mock()
    repo.return_value.get.return_value = snapshot(records)
    customer.return_value.read.return_value = DataReply(state="timeout", message="客户超时")
    reader = BoundedHistoryReader(
        snapshot_factory=repo,
        config_loader=lambda: object(),
        customer_factory=customer,
    )
    monkeypatch.setattr(research_market, "DailyChartService", lambda: DailyChartService(reader))
    app = FastAPI()
    app.include_router(market_data.router)
    app.include_router(research_market.router)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://unit"
    ) as client:
        yield client, repo, customer


async def test_full_stack_chart_and_openapi(chart_client):
    client, repo, customer = chart_client
    response = await client.get(f"{BASE}/futures/chart", params=QUERY)
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["state"] == "available"
    assert data["interval"] == "1D" and data["bars"][0]["close"] == 101
    assert data["bars"][0]["source_version"] == "version-1"
    assert data["history"]["point_in_time_verified"]
    repo.return_value.get.assert_called_once_with("b02-test")
    customer.assert_not_called()
    schema = (await client.get("/openapi.json")).json()
    assert "DailyChartReply" in schema["components"]["schemas"]
    assert "DailyCandle" in schema["components"]["schemas"]
    assert f"{BASE}/{{asset_scope}}/chart" in schema["paths"]


async def test_incomplete_candle_returns_gap_not_fake_values(chart_client):
    client, repo, _ = chart_client
    repo.return_value.get.return_value.records.pop()
    data = (await client.get(f"{BASE}/futures/chart", params=QUERY)).json()["data"]
    assert data["state"] == "insufficient_data" and data["bars"] == []
    assert data["issues"][0]["missing_fields"] == ["close"]


async def test_asof_does_not_allow_later_publication(chart_client):
    client, repo, _ = chart_client
    # 冻结清单晚于as_of也不能让后来才可获得的数据进入当时的研究。
    for r in repo.return_value.get.return_value.records:
        r.available_at = datetime(2026, 1, 20, tzinfo=timezone.utc)
    data = (await client.get(f"{BASE}/futures/chart", params=QUERY)).json()["data"]
    assert data["state"] == "insufficient_data" and not data["bars"]


async def test_customer_failure_has_no_snapshot_fallback(chart_client):
    client, repo, _ = chart_client
    query = {**QUERY, "source_mode": "customer"}
    del query["snapshot_key"]
    data = (await client.get(f"{BASE}/futures/chart", params=query)).json()["data"]
    assert data["state"] == "timeout" and data["bars"] == []
    repo.assert_not_called()


@pytest.mark.parametrize(
    "changes,status",
    [
        ({"start": "invalid"}, 422),
        ({"start": "2026-02-01"}, 422),
        ({"start": "2020-01-01"}, 422),
        ({"interval": "1m"}, 422),
        ({"limit": 201}, 422),
        ({"limit": 0}, 422),
        ({"contract": "TF2703"}, 422),
        ({"selector": "unknown"}, 404),
        ({"as_of": "2026-01-10T00:00:00"}, 422),
        ({"as_of": "2099-01-10T00:00:00Z"}, 422),
        ({"source_version": ""}, 422),
    ],
)
async def test_http_chart_invalid_request_never_reads(chart_client, changes, status):
    client, repo, customer = chart_client
    response = await client.get(f"{BASE}/futures/chart", params={**QUERY, **changes})
    assert response.status_code == status
    repo.assert_not_called()
    customer.assert_not_called()


async def test_unknown_asset_and_disabled_chart(chart_client, monkeypatch):
    client, repo, _ = chart_client
    assert (await client.get(f"{BASE}/unknown/chart", params=QUERY)).status_code == 404
    monkeypatch.setenv("P8_ASSET_FUTURES_ENABLED", "false")
    assert (await client.get(f"{BASE}/futures/chart", params=QUERY)).status_code == 503
    repo.assert_not_called()
