from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock

import pytest

from backend.repositories.market_history_repository import MarketHistoryRepository
from backend.research.instrument_catalog import resolve_instrument


@pytest.mark.parametrize(
    "scope,selector,table",
    [
        ("cgb", "10Y", "yield_data"),
        ("credit", "10Y", "credit_curve"),
        ("ust", "5Y", "treasury_yield"),
        ("futures", "T", "futures_position"),
    ],
)
def test_history_sql_binds_window_and_caps_rows(scope, selector, table):
    connection, cursor = MagicMock(), MagicMock()
    connection.cursor.return_value.__enter__.return_value = cursor
    cm = MagicMock()
    cm.__enter__.return_value = connection
    repo = MarketHistoryRepository()
    repo._connection = lambda: cm
    cursor.fetchall.return_value = [{"day": date(2026, 1, 2), "value": None}]
    context = resolve_instrument(scope, "legacy", selector=selector)
    start, end = date(2026, 1, 1), date(2026, 1, 5)
    rows = repo.read_window(context, start, end)
    sql, args = cursor.execute.call_args.args
    assert table in sql and "BETWEEN %s AND %s" in sql
    assert "LIMIT 201" in sql and "ASC" in sql
    assert "MAX_EXECUTION_TIME(10000)" in sql
    assert args == (selector, start, end)
    assert rows[0]["value"] is None
    connection.commit.assert_not_called()
    if scope == "credit":
        assert "LEFT JOIN" in sql and "y.date=c.trade_date" in sql and "*100" in sql


def test_invalid_history_window_rejected_before_connection():
    repo = MarketHistoryRepository()
    repo._connection = MagicMock(side_effect=AssertionError("no IO"))
    context = resolve_instrument("cgb", "customer", selector="10Y")
    with pytest.raises(ValueError):
        repo.read_window(context, date(2026, 1, 1), date(2026, 1, 2))
    repo._connection.assert_not_called()
