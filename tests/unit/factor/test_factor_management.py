"""验证标准因子目录的活跃度分档、趋势补零与轻量读取。"""

from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from freezegun import freeze_time

from backend.factor import factor_management as catalog


@pytest.fixture
def cursor(monkeypatch):
    connection = MagicMock()
    monkeypatch.setattr(catalog, "get_repo_connection", connection)
    return connection.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value


def test_empty_catalog_avoids_daily_scan(cursor):
    cursor.fetchall.return_value = ()
    assert catalog.get_factors_from_db() == []
    cursor.execute.assert_called_once()


@freeze_time("2026-01-03 14:30:00")
def test_activity_groups_direction_and_seven_calendar_days(cursor):
    now = datetime.now()
    rows = [
        {
            "id": i,
            "news_count": positive + negative,
            "activity_7d": Decimal(positive + negative),
            "activity_30d": Decimal(positive + negative),
            "activity_365d": Decimal(positive + negative),
            "positive_count": Decimal(positive),
            "negative_count": Decimal(negative),
            "neutral_count": Decimal(0),
            "latest_event_at": now if i else None,
        }
        for i, (positive, negative) in enumerate(((0, 0), (1, 1), (1, 2), (4, 1)))
    ]
    cursor.fetchall.side_effect = [
        rows,
        [
            {"factor_id": 3, "event_date": (now - timedelta(days=6)).date(), "event_count": 2},
            {"factor_id": 3, "event_date": now.date(), "event_count": 3},
        ],
    ]

    factors = catalog.get_factors_from_db()
    assert [f["heat_level"] for f in factors] == ["低", "中", "高", "高"]
    assert [f["current_direction"] for f in factors] == ["中性", "中性", "利空", "利多"]
    assert factors[0]["latest_event_at"] is None
    assert factors[0]["trend_7d"] == [0] * 7
    assert factors[3]["latest_event_at"] == "2026-01-03 14:30:00"
    assert factors[3]["trend_7d"] == [2, 0, 0, 0, 0, 0, 3]
    assert factors[3]["recent_news_count"] == 5
    assert isinstance(factors[3]["recent_news_count"], int)
    assert cursor.execute.call_args.args[1] == ("2025-12-28 00:00:00",)


def test_pagination_bounds_and_offset(cursor):
    cursor.fetchone.return_value = {"total": 210}
    cursor.fetchall.return_value = [{"id": 101}]
    assert catalog.get_factors_paged(page=2, page_size=999) == {
        "factors": [{"id": 101}],
        "total": 210,
        "page": 2,
        "page_size": 100,
    }
    assert cursor.execute.call_args.args[1] == (100, 100)


def test_prompt_uses_only_factor_definitions(cursor):
    cursor.fetchall.return_value = [
        {"category": "宏观", "code": "RATE", "name": "利率", "factor_type": "quantitative"},
        {"category": "宏观", "code": "POLICY", "name": "政策", "factor_type": "conceptual"},
    ]
    text = catalog.get_factor_prompt_text()
    assert text.count("【宏观】") == 1
    assert "Quantitative（量化）: RATE(利率)" in text
    assert "Conceptual（非量化）: POLICY(政策)" in text
    cursor.execute.assert_called_once()
    assert "news_factor" not in cursor.execute.call_args.args[0]
