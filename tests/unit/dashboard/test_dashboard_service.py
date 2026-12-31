"""验证仪表盘的覆盖率、时段标签、用户画像与用量聚合，不访问数据库。"""

from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.dashboard import dashboard_service as service
from backend.dashboard.dashboard_service import (
    _coverage_pct,
    peak_slot_label,
    profile_row_to_dict,
)


def test_token_overview_queries_global_and_personal_usage_separately(monkeypatch):
    from backend.routers.dashboard import my_usage_overview

    query = Mock(
        side_effect=[(150, 210, 500, 3, 1, 1), [("chat", 150, 3)], (80, 110, 300, 6, 2, 5, 1)]
    )
    monkeypatch.setattr(service, "execute_query", query)
    overview = service.get_token_overview()
    assert query.call_count == 2
    assert overview["today_failed"] == 1
    assert overview["by_source"] == [{"source": "chat", "tokens": 150, "calls": 3}]

    request = SimpleNamespace(state=SimpleNamespace(username="anonymous"))
    assert my_usage_overview(request)["total_calls"] == 0
    assert query.call_count == 2
    request.state.username = "reader"
    mine = my_usage_overview(request)
    assert query.call_count == 3 and query.call_args.args[1] == ("reader",)
    assert (mine["total_tokens"], mine["today_calls"], mine["failed_calls"]) == (300, 2, 1)
    assert mine["total_calls"] == mine["successful_calls"] + mine["failed_calls"]


def test_token_groups_handle_unlabelled_and_zero_token_models(monkeypatch):
    query = Mock(
        side_effect=[
            [(date(2026, 1, 1), None, 2), (date(2026, 1, 1), "a", 3)],
            [(None, 0, 1)],
        ]
    )
    monkeypatch.setattr(service, "execute_query", query)
    [day] = service.get_token_trend(days=5)
    assert day["unknown"] == 2 and day["total"] == 5
    [model] = service.get_token_by_model(days=5)
    assert model == {"model": "unknown", "tokens": 0, "calls": 1, "percentage": 0.0}
    assert all(call.args[1] == (5,) for call in query.call_args_list)


def test_user_list_binds_search_and_limits_sort_fields(monkeypatch):
    count = Mock(return_value=21)
    query = Mock(
        return_value=[(11, "reader", None, "user", None, "001", 0, "", 10, 12, 14, 2, 1, None)]
    )
    monkeypatch.setattr(service, "safe_one", count)
    monkeypatch.setattr(service, "execute_query", query)
    result = service.get_user_token_list("username", "desc", 20, 20, "O'Neil")
    sql, params = query.call_args.args
    assert "ORDER BY month_tokens DESC" in sql
    assert "O'Neil" not in sql and params == ("%O'Neil%", 20, 20)
    assert count.call_args.args[1] == "%O'Neil%"
    assert result["total_pages"] == 2
    assert result["items"][0]["display_name"] == "reader"


def test_behavior_merges_valid_durations_by_visit_instead_of_route(monkeypatch):
    monkeypatch.setattr(service, "safe_one", Mock(return_value=2))
    query = Mock(
        side_effect=[
            (2, 50),
            (1, 2),
            [(date(2026, 1, 1), 1, 2)],
            [(12, 3, 3)],
            [("/research/1", 3, 90, 2), ("/research/2", 1, 30, 1), ("/news", 1, 0, 0)],
        ]
    )
    monkeypatch.setattr(service, "execute_query", query)
    result = service.build_behavior_stats(days=3)
    assert query.call_count == 5
    assert result["top_page"] == "/research"
    assert result["page_distribution"][0]["count"] == 4
    assert result["page_avg_duration"][0] == {"page_route": "/research", "avg_sec": 40}
    assert result["hourly_heatmap"] == [{"hour": 12, "day_of_week": 3, "count": 3}]


class TestCoveragePct:
    def test_zero_total(self):
        assert _coverage_pct(0, 0, 0) == 0

    def test_normal_percentage_rounded(self):
        assert _coverage_pct(2, 3, 0) == 66.67

    def test_pending_caps_near_full(self):
        assert _coverage_pct(999, 1000, 1) == 99.99

    def test_pending_below_threshold_stays_normal(self):
        assert _coverage_pct(900, 1000, 0) == 90.0


class TestPeakSlotLabel:
    def test_none(self):
        assert peak_slot_label(None) == "未知"

    @pytest.mark.parametrize(
        "hour,label",
        [
            (6, "上午"),
            (11, "上午"),
            (12, "午间"),
            (13, "午间"),
            (14, "下午"),
            (17, "下午"),
            (18, "晚间"),
            (21, "晚间"),
            (0, "深夜"),
            (5, "深夜"),
            (22, "深夜"),
            (23, "深夜"),
        ],
    )
    def test_hour_buckets(self, hour, label):
        assert peak_slot_label(hour) == label


class TestProfileRowToDict:
    @staticmethod
    def _row():
        return (
            1,
            10,
            "user1",  # id, user_id, username
            5,
            100,
            3600,  # sessions, page_views, active_sec
            datetime(2026, 8, 1),
            datetime(2026, 9, 1, 10, 30),  # first/last visit
            3,
            120,
            4.2,  # active_days, avg_session, avg_daily_pages
            '{"a": 1}',
            9,
            '{"1":2}',
            8,
            1,
            1,
            0,
            1,  # distinct_pages, flags(is_power, report, strategy)
            0.2,  # churn_risk_score
            datetime(2026, 9, 1, 10, 30),
            "v2",
            datetime(2026, 9, 1, 10, 30),
        )

    def test_scalar_mapping(self):
        d = profile_row_to_dict(self._row())
        assert d["user_id"] == 10
        assert d["username"] == "user1"
        assert d["total_sessions"] == 5
        assert d["distinct_pages_30d"] == 8

    def test_datetime_fields(self):
        d = profile_row_to_dict(self._row())
        # fmt_dt 默认只到日期; to_iso 输出 ISO 时间
        assert d["first_visit"] == "2026-08-01"
        assert d["last_visit"] == "2026-09-01T10:30:00"

    def test_json_fields_parsed(self):
        d = profile_row_to_dict(self._row())
        assert d["page_affinity"] == {"a": 1}
        assert d["hour_distribution"] == {"1": 2}

    def test_numeric_and_bool_conversions(self):
        d = profile_row_to_dict(self._row())
        assert d["churn_risk_score"] == 0.2
        assert d["avg_daily_pages_30d"] == 4.2
        assert d["is_power_user"] is True
        assert d["is_report_focused"] is False
        assert d["is_strategy_focused"] is True

    def test_none_columns_tolerated(self):
        row = self._row()
        # first_visit / last_visit / json 字段为空
        row = tuple(None if i in (6, 11, 13) else v for i, v in enumerate(row))
        d = profile_row_to_dict(row)
        assert d["first_visit"] is None
        assert d["page_affinity"] == {}
        assert d["hour_distribution"] == {}
