"""检查收益率表格导入、期限映射、报告摘要和新闻事件窗口。"""

from datetime import date
from decimal import Decimal
from unittest.mock import Mock

import pandas as pd
import pytest
from fastapi import HTTPException

from backend.common import db_yield
from backend.routers import news


def test_excel_import_maps_columns_and_skips_empty_cells(monkeypatch, tmp_path):
    path = tmp_path / "收益率.xlsx"
    pd.DataFrame(
        {
            "日期": ["2026-01-01", "2026-01-02"],
            "国债10年": [2.1, None],
            "5Y": [1.9, 0.0],
            "备注": ["a", "b"],
        }
    ).to_excel(path, index=False)
    write = Mock(return_value=2)
    monkeypatch.setattr(db_yield, "execute_batch", write)
    assert db_yield.import_yield_data_from_excel(path) == {"parsed": 3, "inserted": 2}
    write.assert_called_once()
    sql, values = write.call_args.args
    assert "INSERT IGNORE" in sql
    assert values == [
        ("2026-01-01", "10Y", 2.1),
        ("2026-01-01", "5Y", 1.9),
        ("2026-01-02", "5Y", 0.0),
    ]


@pytest.mark.parametrize("table", [{}, {"日期": ["2026-01-01"], "备注": ["空"]}])
def test_empty_excel_import_does_not_connect(monkeypatch, table):
    monkeypatch.setattr(pd, "read_excel", lambda path: pd.DataFrame(table))
    write = Mock()
    monkeypatch.setattr(db_yield, "execute_batch", write)
    assert db_yield.import_yield_data_from_excel() == {"parsed": 0, "inserted": 0}
    write.assert_not_called()


def test_summary_keeps_long_history_and_computes_only_short_window(monkeypatch):
    query = Mock(
        return_value=[
            ("10Y", date(2026, 1, 1), Decimal("9.2")),
            ("10Y", date(2026, 1, 5), Decimal("2")),
            ("10Y", date(2026, 1, 10), Decimal("2.2")),
            ("5Y", date(2026, 1, 10), Decimal("1.5")),
        ]
    )
    monkeypatch.setattr(db_yield, "execute_query", query)
    result = db_yield.get_yield_data_and_market_summary("2026-01-10", periods=["10年", "5Y"])
    assert query.call_args.args[1] == (date(2025, 12, 11), date(2026, 1, 10), "10Y", "5Y")
    assert len(result["yield_data"]["10年"]) == 3
    assert result["yield_data"]["5Y"][0]["value"] == 1.5
    assert result["market_summary"] == {
        "10年": {
            "latest": 2.2,
            "change": 0.2,
            "change_pct": 10.0,
            "volatility": 0.1,
            "trend": "上行",
        }
    }
    assert db_yield.get_yield_data_and_market_summary("2026-01-10", periods=[]) == {
        "market_summary": {},
        "yield_data": {},
    }
    query.assert_called_once()


def test_yield_series_uses_database_code_and_preserves_date(monkeypatch):
    day = date(2026, 1, 2)
    query = Mock(return_value=[(day, Decimal("1.2345"))])
    monkeypatch.setattr(db_yield, "execute_query", query)
    assert news.get_yields("2026-01-01", "2026-01-03", "10年")["data"] == [
        {"date": day, "value": 1.2345}
    ]
    assert query.call_args.args[1] == ("2026-01-01", "2026-01-03", "10Y")


@pytest.mark.parametrize("day,first,changes", [(2, 2, [-50, 0]), (3, 2, [0, 100]), (1, 0, [])])
def test_window_uses_publish_day_or_first_observation(monkeypatch, day, first, changes):
    published = date(2026, 1, day)
    query = Mock(
        return_value=[
            (published, date(2026, 1, 1), first),
            (published, date(2026, 1, 2), 4),
        ]
    )
    monkeypatch.setattr(db_yield, "execute_query", query)
    result = news.get_news_yield_data(9, "10年", 3, 5)["data"]
    query.assert_called_once()
    assert query.call_args.args[1] == (3, 5, 9, "10Y")
    assert result["publish_date"] == published
    assert [item["value"] for item in result["data"]] == [first, 4]
    assert [item["change"] for item in result["relative_changes"]] == changes


def test_missing_news_or_no_observations_returns_not_found(monkeypatch):
    monkeypatch.setattr(db_yield, "execute_query", Mock(return_value=[]))
    with pytest.raises(HTTPException) as error:
        news.get_news_yield_data(9, "10年", 3, 5)
    assert error.value.status_code == 404
