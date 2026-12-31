"""验证标准因子写入、重复登记、活跃度趋势、分页和提示词查询。"""

import pytest
from freezegun import freeze_time

from backend.common.database import get_repo_connection
from backend.common.db_factor import register_factor, save_news_factor_relation
from backend.factor.factor_management import (
    get_factor_prompt_text,
    get_factors_from_db,
    get_factors_paged,
)
from tests.integration.helpers import insert_news

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clean(clean_tables):
    clean_tables("news_factor", "news", "factor")


def _register(category, code, name, factor_type):
    with get_repo_connection() as conn, conn.cursor() as cursor:
        result = register_factor(cursor, category, code, name, factor_type)
        conn.commit()
        return result


class TestFactorManagementDb:
    def test_add_and_list(self):
        _, created = _register("MACRO", "RATE", "利率", "quantitative")
        assert created
        factors = get_factors_from_db()
        assert any(f["code"] == "RATE" for f in factors)
        assert any(f["name"] == "利率" for f in factors)

    def test_duplicate_code_reuses_original_id_and_definition(self):
        factor_id, created = _register("MACRO", "DUPE", "甲", "quantitative")
        assert created
        assert _register("OTHER", "DUPE", "乙", "conceptual") == (factor_id, False)
        [factor] = get_factors_from_db()
        assert (factor["name"], factor["category"], factor["heat_level"]) == ("甲", "MACRO", "低")

    @freeze_time("2026-09-07 18:00:00")
    def test_daily_counts_use_publication_day_and_fill_gaps(self, mysql_conn):
        factor_id, _ = _register("MACRO", "RATE", "利率", "quantitative")
        with mysql_conn.cursor() as cursor:
            for day in (1, 1, 7):
                news_id = insert_news(mysql_conn, pub_time=f"2026-09-{day:02} 09:30:00")
                save_news_factor_relation(cursor, news_id, factor_id, {"direction": "利好"}, "test")
        mysql_conn.commit()
        [row] = get_factors_from_db()
        assert row["trend_7d"] == [2, 0, 0, 0, 0, 0, 1]
        assert row["recent_news_count"] == row["positive_count"] == 3
        assert row["current_direction"] == "利多"

    def test_paged_returns_rows_and_total(self):
        _register("MACRO", "A", "甲", "quantitative")
        _register("LIQUIDITY", "B", "乙", "conceptual")
        page = get_factors_paged(page=1, page_size=10)
        assert page["total"] == 2
        codes = {f["code"] for f in page["factors"]}
        assert codes == {"A", "B"}
        assert page["page"] == 1

    def test_prompt_text_mentions_factor(self):
        _register("MACRO", "RATE", "利率", "quantitative")
        text = get_factor_prompt_text()
        assert "RATE" in text
