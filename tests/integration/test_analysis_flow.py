"""使用测试库验证新闻分析、候选发现与因子关联在同一事务中的写入和回滚。"""

import json
from types import SimpleNamespace

import pymysql
import pytest

from backend.analysis import analysis_chain, result_processor
from backend.analysis.analyzer import process_single_news_analysis
from backend.common import db_factor
from backend.common.database import execute_query
from tests.integration.helpers import insert_factor, insert_news


def _openai_response(content: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=None,
    )


VALID_STAGE_JSON = {
    "event_extraction": {
        "summary": "央行降息",
        "triggers": [{"event": "降息", "evidence": "新闻正文"}],
        "economic_variables": ["流动性"],
        "uncertainties": [],
        "insufficient_information": False,
    },
    "factor_linking": {
        "factors": [
            {
                "code": "RATE",
                "name": "利率",
                "category": "MACRO",
                "type": "quantitative",
                "direction": "positive",
                "logic_impact": "降息 → 流动性宽松 → 收益率下行",
                "is_new_discovery": False,
            }
        ]
    },
    "decision": {
        "direction": "positive",
        "horizon": "短期",
        "reason": "降息预期支撑债市",
        "dominant_logic": "流动性宽松",
        "conflicts": [],
    },
}


def _stage_json_for_prompt(prompt: str) -> str:
    if "【阶段2：因子匹配与传导】" in prompt:
        stage = "factor_linking"
    elif "【阶段3：方向与冲突汇总】" in prompt:
        stage = "decision"
    else:
        stage = "event_extraction"
    return json.dumps(VALID_STAGE_JSON[stage], ensure_ascii=False)


class TestAnalysisFlow:
    @pytest.fixture(autouse=True)
    def _fake_llm(self, monkeypatch):
        async def _fake(**kwargs):
            prompt = kwargs["messages"][0]["content"]
            return _openai_response(_stage_json_for_prompt(prompt))

        monkeypatch.setattr(analysis_chain, "llm_completion_with_retry", _fake)

    @pytest.fixture(autouse=True)
    def _clean(self, clean_tables):
        clean_tables(
            "news_factor",
            "analysis",
            "factor",
            "news",
        )

    async def test_persists_analysis_and_factor_relation(self, mysql_conn):
        factor_id = insert_factor(mysql_conn, "RATE", "利率")
        news_id = insert_news(mysql_conn, title="央行宣布降息")

        result = await process_single_news_analysis(news_id)

        assert result["success"] is True, result.get("message")
        # analysis 表落库
        rows = execute_query(
            "SELECT direction, horizon, reason, process_json FROM analysis WHERE news_id=%s",
            (news_id,),
        )
        assert rows, "analysis 未落库"
        assert rows[0][0] == "positive"
        assert "降息" in rows[0][2]
        process = json.loads(rows[0][3])
        assert [stage["key"] for stage in process["stages"]] == [
            "event_extraction",
            "factor_linking",
            "decision",
        ]
        # news_factor 关联落库
        nf = execute_query(
            "SELECT factor_id, direction FROM news_factor WHERE news_id=%s",
            (news_id,),
        )
        assert nf and nf[0][0] == factor_id

    async def test_new_factor_and_discovery_roll_back_with_relation(
        self, mysql_conn, test_db_name, monkeypatch
    ):
        assert test_db_name.endswith("_test")
        assert execute_query("SELECT DATABASE()", one=True) == (test_db_name,)
        news_id = insert_news(mysql_conn, title="回滚验证")
        monkeypatch.setattr(result_processor, "closest_factor", lambda *_: (None, 0.1))
        save_relation = db_factor.save_news_factor_relation
        history_count = execute_query(
            "SELECT COUNT(*) FROM factor_discovery_history WHERE source_news_id=%s",
            (news_id,),
            one=True,
        )
        saved = []

        def fail_after_insert(cursor, *args):
            save_relation(cursor, *args)
            cursor.execute("SELECT COUNT(*) FROM news_factor WHERE news_id=%s", (news_id,))
            saved.append(cursor.fetchone()[0])
            raise pymysql.OperationalError(1205, "模拟写入中断")

        monkeypatch.setattr(db_factor, "save_news_factor_relation", fail_after_insert)
        result = await process_single_news_analysis(news_id)
        assert not result["success"] and "模拟写入中断" in result["message"]
        assert saved == [1]
        for table in ("analysis", "news_factor"):
            assert execute_query(
                f"SELECT COUNT(*) FROM {table} WHERE news_id=%s", (news_id,), one=True
            ) == (0,)
        assert execute_query("SELECT COUNT(*) FROM factor WHERE code='RATE'", one=True) == (0,)
        assert (
            execute_query(
                "SELECT COUNT(*) FROM factor_discovery_history WHERE source_news_id=%s",
                (news_id,),
                one=True,
            )
            == history_count
        )

    async def test_bad_llm_json_returns_failure_and_rolls_back(self, monkeypatch, mysql_conn):
        async def _bad(**kwargs):
            return _openai_response("抱歉，无法从新闻中提取结构化因子。")

        monkeypatch.setattr(analysis_chain, "llm_completion_with_retry", _bad)
        news_id = insert_news(mysql_conn, title="无法分析的新闻")

        result = await process_single_news_analysis(news_id)

        assert result["success"] is False
        # 失败时不应该有 analysis 落库（事务回滚）
        count = execute_query("SELECT COUNT(*) FROM analysis WHERE news_id=%s", (news_id,))
        assert count[0][0] == 0

    async def test_llm_exception_returns_failure(self, monkeypatch, mysql_conn):
        async def _boom(**kwargs):
            raise RuntimeError("upstream 500")

        monkeypatch.setattr(analysis_chain, "llm_completion_with_retry", _boom)
        news_id = insert_news(mysql_conn)
        result = await process_single_news_analysis(news_id)
        assert result["success"] is False


pytestmark = pytest.mark.integration
