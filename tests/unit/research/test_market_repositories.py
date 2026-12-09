from __future__ import annotations

from contextlib import contextmanager
from datetime import date

import pytest

from backend.repositories.futures_position_repository import FuturesPositionRepository
from backend.repositories.market_observation_repository import MarketObservationRepository


class FakeCursor:
    def __init__(self, batches):
        self._batches = list(batches)
        self._rows = []
        self.executed = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        self._rows = self._batches.pop(0) if self._batches else []

    def fetchall(self):
        return self._rows


class FakeConnection:
    def __init__(self, cursor):
        self._cursor = cursor

    def cursor(self):
        return self._cursor


@pytest.fixture
def fake_db(monkeypatch):
    def install(repo, batches):
        cursor = FakeCursor(batches)
        connection = FakeConnection(cursor)

        @contextmanager
        def fake_connection():
            yield connection

        monkeypatch.setattr(repo, "_connection", fake_connection)
        return cursor

    return install


def assert_mysql57_compatible(cursor: FakeCursor) -> None:
    for sql, _ in cursor.executed:
        normalized = " ".join(sql.upper().split())
        assert "ROW_NUMBER" not in normalized
        assert "OVER (" not in normalized


def test_cn_yield_series_fetches_latest_rows_per_term_in_ascending_order(fake_db):
    repo = MarketObservationRepository()
    first = date(2026, 12, 4)
    second = date(2026, 12, 5)
    cursor = fake_db(
        repo,
        [
            [{"date": second, "value": 2.1}, {"date": first, "value": 2.0}],
            [{"date": second, "value": 1.6}, {"date": first, "value": 1.5}],
        ],
    )

    result = repo.get_cn_yield_series(["10Y", "2Y"], 60)

    assert list(result) == ["10Y", "2Y"]
    assert result["10Y"] == [
        {"date": "2026-12-04", "value": 2.0},
        {"date": "2026-12-05", "value": 2.1},
    ]
    assert result["2Y"] == [
        {"date": "2026-12-04", "value": 1.5},
        {"date": "2026-12-05", "value": 1.6},
    ]
    assert [params for _, params in cursor.executed] == [("10Y", 60), ("2Y", 60)]
    assert_mysql57_compatible(cursor)


def test_futures_trend_picks_main_contract_per_day(fake_db):
    repo = FuturesPositionRepository()
    first = date(2026, 12, 4)
    second = date(2026, 12, 5)
    cursor = fake_db(
        repo,
        [
            [{"trade_date": second}, {"trade_date": first}],
            [
                {"trade_date": first, "contract": "T2612", "long_total": 400, "short_total": 400},
                {"trade_date": first, "contract": "T2703", "long_total": 100, "short_total": 100},
                {"trade_date": second, "contract": "T2612", "long_total": 100, "short_total": 100},
                {"trade_date": second, "contract": "T2703", "long_total": 250, "short_total": 250},
            ],
        ],
    )

    result = repo.get_ratio_trend("T", 60)

    assert [(row["date"], row["contract"]) for row in result] == [
        ("2026-12-04", "T2612"),
        ("2026-12-05", "T2703"),
    ]
    assert [row["ratio"] for row in result] == [1.0, 1.0]
    assert cursor.executed[0][1] == ("T", 60)
    assert cursor.executed[1][1] == ("T", second, first)
    assert_mysql57_compatible(cursor)


def test_futures_trend_without_trade_dates_skips_aggregate_query(fake_db):
    repo = FuturesPositionRepository()
    cursor = fake_db(repo, [[]])

    assert repo.get_ratio_trend("T", 60) == []
    assert len(cursor.executed) == 1
    assert_mysql57_compatible(cursor)


def test_futures_comparison_picks_main_contract_per_variety(fake_db):
    repo = FuturesPositionRepository()
    trade_date = date(2026, 12, 5)
    cursor = fake_db(
        repo,
        [
            [
                {"variety": "T", "contract": "T2612", "long_total": 400, "short_total": 400},
                {"variety": "T", "contract": "T2703", "long_total": 100, "short_total": 100},
                {"variety": "TF", "contract": "TF2612", "long_total": 100, "short_total": 100},
                {"variety": "TF", "contract": "TF2703", "long_total": 450, "short_total": 450},
            ]
        ],
    )

    result = repo.get_variety_comparison(trade_date)

    assert [row["variety"] for row in result] == ["T", "TF"]
    assert [(row["long_total"], row["short_total"]) for row in result] == [(400, 400), (450, 450)]
    assert cursor.executed[0][1] == (trade_date,)
    assert_mysql57_compatible(cursor)


def test_main_contract_tie_is_stable():
    current = {"contract": "T2612", "long_total": 100, "short_total": 100}
    candidate = {"contract": "T2703", "long_total": 100, "short_total": 100}

    assert FuturesPositionRepository._is_better_main_contract(candidate, current) is False
    assert FuturesPositionRepository._is_better_main_contract(current, candidate) is True
