"""验证测试库中用户、新闻和收益率记录的读写与关联。"""

from datetime import date

import pandas as pd
import pytest

from backend.common import db_yield
from backend.common.database import execute_query, execute_update
from tests.integration.helpers import insert_news, insert_user

pytestmark = pytest.mark.integration


class TestDatabaseRoundtrip:
    def test_yield_import_and_news_window(self, mysql_conn, clean_tables, tmp_path):
        clean_tables("yield_data", "news")
        news_id = insert_news(mysql_conn, pub_time="2026-09-03 14:55:00")
        path = tmp_path / "国债.xlsx"
        pd.DataFrame(
            {
                "日期": [f"2026-09-{day:02}" for day in range(1, 6)],
                "10年": [1.6, 1.8, 2.0, 2.2, 2.4],
                "5Y": [1.1, 1.2, 1.3, None, 1.4],
            }
        ).to_excel(path, index=False)
        assert db_yield.import_yield_data_from_excel(path) == {"parsed": 9, "inserted": 9}
        assert db_yield.import_yield_data_from_excel(path)["inserted"] == 0
        window = db_yield.get_news_yield_window(news_id, "10年", 1, 1)
        assert window["publish_date"] == date(2026, 9, 3)
        assert (window["window_start"], window["window_end"]) == ("2026-09-02", "2026-09-04")
        assert [item["change"] for item in window["relative_changes"]] == [-10, 0, 10]
        summary = db_yield.get_yield_data_and_market_summary("2026-09-05")
        assert summary["market_summary"]["10年"]["change"] == 0.8
        assert len(summary["yield_data"]["5年"]) == 4

    def test_users_roundtrip(self, mysql_conn, clean_tables):
        clean_tables("users")
        username = "roundtrip_user_1"
        insert_user(mysql_conn, username)

        row = execute_query(
            "SELECT username, password FROM users WHERE username=%s",
            (username,),
            one=True,
        )
        assert row and row[0] == username

        execute_update("DELETE FROM users WHERE username=%s", (username,))
        gone = execute_query("SELECT id FROM users WHERE username=%s", (username,), one=True)
        assert not gone

    def test_news_roundtrip(self, mysql_conn, clean_tables):
        clean_tables("news")
        title = "roundtrip-集成-新闻"
        news_id = insert_news(mysql_conn, title=title)

        row = execute_query("SELECT title FROM news WHERE id=%s", (news_id,), one=True)
        assert row and row[0] == title

        execute_update("DELETE FROM news WHERE id=%s", (news_id,))
        gone = execute_query("SELECT id FROM news WHERE id=%s", (news_id,), one=True)
        assert not gone

    def test_yield_data_roundtrip(self, mysql_conn, clean_tables):
        clean_tables("yield_data")
        with mysql_conn.cursor() as cur:
            cur.execute(
                "INSERT INTO yield_data (date, period, value) VALUES (%s, %s, %s)",
                ("2026-09-01", "10Y", 2.1000),
            )
        row = execute_query(
            "SELECT value FROM yield_data WHERE date=%s AND period=%s",
            ("2026-09-01", "10Y"),
            one=True,
        )
        assert row and abs(float(row[0]) - 2.1) < 1e-6
        execute_update(
            "DELETE FROM yield_data WHERE date=%s AND period=%s",
            ("2026-09-01", "10Y"),
        )
