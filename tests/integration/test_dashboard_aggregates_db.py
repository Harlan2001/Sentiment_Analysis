"""在单一测试库连接的临时表中核对管理看板汇总，避免读写已有业务数据。"""

import pytest

from backend.dashboard import dashboard_service as dashboard
from backend.dashboard import helpers

pytestmark = pytest.mark.integration


@pytest.fixture
def dashboard_tables(mysql_conn, test_db_name, monkeypatch):
    assert test_db_name.endswith("_test")
    tables = ("users", "llm_usage_log", "user_session", "user_page_view", "user_behavior_profile")
    with mysql_conn.cursor() as cursor:
        cursor.execute("SELECT DATABASE()")
        assert cursor.fetchone() == (test_db_name,)

        def query(sql, params=(), one=False):
            cursor.execute(sql, params)
            return cursor.fetchone() if one else cursor.fetchall()

        # 临时表仅对创建它的会话可见，统计服务及其辅助函数必须使用同一连接。
        monkeypatch.setattr(dashboard, "execute_query", query)
        monkeypatch.setattr(helpers, "execute_query", query)
        try:
            for name in tables:
                # MySQL 不允许在同一条 LIKE 语句里使用同名源表和目标表。
                cursor.execute(f"CREATE TEMPORARY TABLE dashboard_shape LIKE {name}")
                cursor.execute(f"CREATE TEMPORARY TABLE {name} LIKE dashboard_shape")
                cursor.execute("DROP TEMPORARY TABLE dashboard_shape")
            cursor.execute("INSERT INTO users (id, username, password) VALUES (1, 'reader', '')")
            yield cursor
        finally:
            for name in (*tables, "dashboard_shape"):
                cursor.execute(f"DROP TEMPORARY TABLE IF EXISTS {name}")


def test_token_aggregates_separate_account_system_and_previous_month(dashboard_tables):
    assert dashboard.get_token_overview()["all_tokens"] == 0
    assert dashboard.get_user_token_overview("reader")["total_calls"] == 0
    dashboard_tables.execute(
        """INSERT INTO llm_usage_log
           (user_id, username, call_source, model_name, total_tokens, success, created_at) VALUES
           (1, 'reader', 'chat', 'a', 100, 1, NOW()),
           (1, 'reader', 'chat', 'b', 20, 0, NOW()),
           (0, 'system', 'analysis', 'a', 30, 1, NOW()),
           (1, 'reader', 'chat', 'a', 80, 1, DATE_SUB(CURDATE(), INTERVAL 1 MONTH))"""
    )
    assert dashboard.get_token_overview() == {
        "today_tokens": 150,
        "month_tokens": 150,
        "all_tokens": 230,
        "today_calls": 3,
        "today_users": 1,
        "today_failed": 1,
        "by_source": [
            {"source": "chat", "tokens": 120, "calls": 2},
            {"source": "analysis", "tokens": 30, "calls": 1},
        ],
    }
    mine = dashboard.get_user_token_overview("reader")
    assert (mine["month_tokens"], mine["total_tokens"], mine["today_calls"]) == (120, 200, 2)
    assert (mine["successful_calls"], mine["failed_calls"]) == (2, 1)
    assert dashboard.get_token_trend(7)[0]["total"] == 150
    assert [row["tokens"] for row in dashboard.get_token_by_model(7)] == [130, 20]
    assert dashboard.get_leader_overview()["today_tokens"] == 120
    assert dashboard.get_user_token_list(search="read")["items"][0]["total_tokens"] == 200
    assert dashboard.get_user_token_list(search="missing")["items"] == []


def test_behavior_aggregates_merge_page_routes_and_ignore_zero_durations(dashboard_tables):
    assert dashboard.build_behavior_stats()["top_page"] is None
    dashboard_tables.execute(
        """INSERT INTO user_session (id, user_id, username, login_time, duration_sec)
           VALUES (1, 1, 'reader', NOW(), 70), (2, 1, 'reader', NOW(), 0)"""
    )
    dashboard_tables.execute(
        """INSERT INTO user_page_view
           (session_id, user_id, username, page_route, enter_time, duration_sec) VALUES
           (1, 1, 'reader', '/research/1', NOW(), 60),
           (1, 1, 'reader', '/research/2', NOW(), 10),
           (1, 1, 'reader', '/research/2', NOW(), 20),
           (2, 1, 'reader', '/research/2', NOW(), 0),
           (2, 1, 'reader', '/news', NOW(), NULL)"""
    )
    dashboard_tables.execute(
        """INSERT INTO user_behavior_profile (user_id, username, is_power_user, churn_risk_score)
           VALUES (1, 'reader', 1, 0.7)"""
    )
    data = dashboard.build_behavior_stats(days=7)
    assert (data["sessions_today"], data["avg_duration_7d"]) == (2, 70)
    assert data["top_page"] == "/research"
    assert data["page_distribution"][0]["count"] == 4
    assert data["page_avg_duration"][0] == {"page_route": "/research", "avg_sec": 30}
    assert data["activity_trend"][0]["dau"] == 1
    assert data["active_users_today"] == 1
    assert data["power_users"] == data["churn_risk_users"] == 1
    overview = dashboard.get_leader_overview()
    assert overview["active_today"] == overview["active_30d"] == overview["total_users"] == 1
    assert overview["power_users"] == overview["churn_risk_users"] == 1
