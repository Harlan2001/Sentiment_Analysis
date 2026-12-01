"""Business-date metadata for discover market reads (no real database)."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock

from backend.routers import discover


class MarketCursor:
    def __init__(self, yield_rows: list[tuple]):
        self.yield_rows = yield_rows
        self.rows: list[tuple] = []

    def execute(self, sql: str, _params=()):
        normalized = " ".join(sql.split())
        if normalized.startswith("SELECT period, date, value FROM yield_data"):
            self.rows = self.yield_rows
        elif "FROM news_factor" in normalized:
            self.rows = []
        else:
            raise AssertionError(f"Unexpected market-panel SQL: {normalized}")

    def fetchall(self):
        return self.rows


def _patch_market_db(monkeypatch, rows: list[tuple]):
    cursor = MarketCursor(rows)
    connection = MagicMock()
    connection.cursor.return_value = cursor

    @contextmanager
    def fake_connection():
        yield connection

    monkeypatch.setattr(discover, "get_db_connection", fake_connection)
    forecast = MagicMock()
    forecast.get_latest_prediction.return_value = None
    monkeypatch.setattr(discover, "_forecast_repository", lambda: forecast)


def test_market_panel_uses_overall_and_per_period_trade_dates(monkeypatch):
    _patch_market_db(monkeypatch, [
        ("10Y", date(2026, 11, 20), Decimal("1.80")),
        ("10Y", date(2026, 11, 19), Decimal("1.82")),
        ("2Y", date(2026, 11, 18), Decimal("1.40")),
        ("2Y", date(2026, 11, 17), Decimal("1.41")),
    ])

    payload = discover.market_panel()["data"]
    yields = payload["yields"]

    assert yields["data_as_of"] == "2026-11-20"
    assert yields["update_date"] == "2026-11-20"
    by_period = {item["period"]: item for item in yields["items"]}
    assert by_period["10Y"]["latest_trade_date"] == "2026-11-20"
    assert by_period["2Y"]["latest_trade_date"] == "2026-11-18"
    assert datetime.fromisoformat(payload["generated_at"]).tzinfo is not None


def test_market_panel_empty_data_does_not_fall_back_to_today(monkeypatch):
    _patch_market_db(monkeypatch, [])

    yields = discover.market_panel()["data"]["yields"]

    assert yields["items"] == []
    assert yields["data_as_of"] is None
    assert yields["update_date"] is None


class YieldDetailCursor:
    def __init__(self, points: list[tuple]):
        self.points = points
        self.rows: list[tuple] = []

    def execute(self, sql: str, _params=()):
        normalized = " ".join(sql.split())
        if "INTERVAL 30 DAY" in normalized:
            self.rows = self.points
        elif normalized.startswith("SELECT MAX(value), MIN(value)"):
            self.rows = [(None, None)]
        elif "INTERVAL 14 DAY" in normalized:
            self.rows = list(reversed(self.points))
        else:
            raise AssertionError(f"Unexpected yield-detail SQL: {normalized}")

    def fetchall(self):
        return self.rows

    def fetchone(self):
        return self.rows[0] if self.rows else None


def test_yield_detail_uses_latest_observation_date(monkeypatch):
    points = [
        (date(2026, 11, 20), Decimal("1.80")),
        (date(2026, 11, 19), Decimal("1.80")),
    ]
    cursor = YieldDetailCursor(points)
    connection = MagicMock()
    connection.cursor.return_value = cursor

    @contextmanager
    def fake_connection():
        yield connection

    monkeypatch.setattr(discover, "get_db_connection", fake_connection)

    payload = discover.yield_detail(period="10Y")["data"]

    assert payload["latest_trade_date"] == "2026-11-20"
    assert payload["update_date"] == "2026-11-20"
    assert datetime.fromisoformat(payload["generated_at"]).tzinfo is not None
