"""analysis/analyzer 与三阶段链单测。

不碰真实 DB / LLM：新闻读取、LLM、因子目录、MySQL checkpointer 和 lock 均打桩；
checkpoint 使用内存实现以覆盖续跑语义。
"""

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from backend.analysis import analysis_chain, analyzer
from backend.analysis.analyzer import (
    AnalysisError,
    analyze_bond_yield_async,
    fallback_analysis_result,
)


def _resp(content: str):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        usage=None,
    )


def _event_json() -> dict:
    return {
        "summary": "央行宣布降息，流动性宽松预期升温",
        "triggers": [{"event": "央行宣布降息", "evidence": "新闻标题"}],
        "economic_variables": ["流动性", "利率预期"],
        "uncertainties": [],
        "insufficient_information": False,
    }


def _factor_json() -> dict:
    return {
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
    }


def _decision_json() -> dict:
    return {
        "direction": "positive",
        "horizon": "短期",
        "reason": "降息释放宽松信号，流动性改善并推动收益率下行",
        "dominant_logic": "货币政策宽松主导",
        "conflicts": [],
    }


def _stage_payload(stage: str) -> dict:
    return {
        "event_extraction": _event_json(),
        "factor_linking": _factor_json(),
        "decision": _decision_json(),
    }[stage]


def _stage_from_prompt(prompt: str) -> str:
    if "【阶段2：因子匹配与传导】" in prompt:
        return "factor_linking"
    if "【阶段3：方向与冲突汇总】" in prompt:
        return "decision"
    return "event_extraction"


def _news(publish_date: str = "2026-09-01") -> dict:
    return {
        "title": "央行宣布降息",
        "content": "……全文……",
        "publish_date": publish_date,
    }


@pytest.fixture
def memory_saver():
    try:
        from langgraph.checkpoint.memory import InMemorySaver

        return InMemorySaver()
    except ImportError:  # pragma: no cover - 兼容旧版 LangGraph
        from langgraph.checkpoint.memory import MemorySaver

        return MemorySaver()


@pytest.fixture(autouse=True)
def _patch_chain(monkeypatch, memory_saver):
    async def _default(**kwargs):
        prompt = kwargs["messages"][0]["content"]
        stage = _stage_from_prompt(prompt)
        return _resp(json.dumps(_stage_payload(stage), ensure_ascii=False))

    @asynccontextmanager
    async def _open_saver():
        yield memory_saver

    @asynccontextmanager
    async def _noop_lock(*args, **kwargs):
        yield

    monkeypatch.setattr(analysis_chain, "async_chat_completion", _default)
    monkeypatch.setattr(
        analysis_chain,
        "get_factor_prompt_text",
        lambda: "【MACRO】\n  Quantitative（量化）: RATE(利率)",
    )
    monkeypatch.setattr(analysis_chain, "log_llm_usage", lambda **kwargs: None)
    monkeypatch.setattr(analysis_chain, "open_mysql_checkpointer", _open_saver)
    monkeypatch.setattr(analysis_chain, "news_analysis_lock", _noop_lock)


def _stub_news(monkeypatch, news_row):
    monkeypatch.setattr(
        analyzer.DBOperations, "get_news_by_id", staticmethod(lambda news_id: news_row)
    )


class TestFallbackAnalysisResult:
    def test_returns_neutral_with_reason(self):
        result = fallback_analysis_result("无法获取新闻发布日期")
        assert result["direction"] == "neutral"
        assert result["reason"] == "无法获取新闻发布日期"
        assert result["factors"] == []


class TestAnalyzeBondYield:
    async def test_success_main_path(self, monkeypatch):
        _stub_news(monkeypatch, _news())
        result = await analyze_bond_yield_async(news_id=1)

        assert result["direction"] == "positive"
        assert result["horizon"] == "短期"
        assert result["factors"][0]["code"] == "RATE"
        assert [stage["key"] for stage in result["analysis_process"]["stages"]] == [
            "event_extraction",
            "factor_linking",
            "decision",
        ]
        assert result["analysis_process"]["stages"][0]["output"]["summary"]

    async def test_missing_publish_date_returns_fallback(self, monkeypatch):
        _stub_news(monkeypatch, _news(publish_date=""))
        result = await analyze_bond_yield_async(news_id=1)
        assert result["direction"] == "neutral"
        assert "发布日" in result["reason"]
        assert "analysis_process" not in result

    async def test_zero_news_id_raises(self, monkeypatch):
        with pytest.raises(AnalysisError, match="无法获取新闻ID"):
            await analyze_bond_yield_async(news_id=0)

    async def test_news_not_found_raises(self, monkeypatch):
        _stub_news(monkeypatch, None)
        with pytest.raises(AnalysisError, match="新闻不存在"):
            await analyze_bond_yield_async(news_id=42)

    async def test_empty_llm_content_raises(self, monkeypatch):
        _stub_news(monkeypatch, _news())

        async def _empty(**kwargs):
            return _resp("")

        monkeypatch.setattr(analysis_chain, "async_chat_completion", _empty)
        with pytest.raises(AnalysisError, match="LLM API调用失败"):
            await analyze_bond_yield_async(news_id=1)

    async def test_llm_content_without_json_raises(self, monkeypatch):
        _stub_news(monkeypatch, _news())

        async def _nojson(**kwargs):
            return _resp("抱歉，我无法判断。")

        monkeypatch.setattr(analysis_chain, "async_chat_completion", _nojson)
        with pytest.raises(AnalysisError, match="LLM API调用失败"):
            await analyze_bond_yield_async(news_id=1)

    async def test_json_decode_error_raises_specific(self, monkeypatch):
        _stub_news(monkeypatch, _news())

        async def _badjson(**kwargs):
            return _resp('{"direction": ::broken::}')

        monkeypatch.setattr(analysis_chain, "async_chat_completion", _badjson)
        with pytest.raises(AnalysisError, match="LLM JSON解析错误"):
            await analyze_bond_yield_async(news_id=1)

    async def test_llm_exception_raises(self, monkeypatch):
        _stub_news(monkeypatch, _news())

        async def _boom(**kwargs):
            raise RuntimeError("upstream 500")

        monkeypatch.setattr(analysis_chain, "async_chat_completion", _boom)
        with pytest.raises(AnalysisError, match="LLM API调用失败"):
            await analyze_bond_yield_async(news_id=1)

    async def test_llm_receives_model_and_chained_prompts(self, monkeypatch):
        _stub_news(monkeypatch, _news())
        calls = []

        async def _spy(**kwargs):
            calls.append(kwargs)
            prompt = kwargs["messages"][0]["content"]
            stage = _stage_from_prompt(prompt)
            return _resp(json.dumps(_stage_payload(stage), ensure_ascii=False))

        monkeypatch.setattr(analysis_chain, "async_chat_completion", _spy)
        await analyze_bond_yield_async(news_id=1, model_name="glm")

        assert len(calls) == 3
        assert all(call["model"] for call in calls)
        assert all(call["max_tokens"] == 2000 for call in calls)
        assert all(call["response_format"] == {"type": "json_object"} for call in calls)
        assert all(call["extra_body"] == {"enable_thinking": False} for call in calls)
        assert "央行宣布降息" in calls[0]["messages"][0]["content"]
        assert "RATE(利率)" in calls[1]["messages"][0]["content"]
        assert "流动性宽松预期升温" in calls[1]["messages"][0]["content"]
        assert "货币政策宽松主导" not in calls[2]["messages"][0]["content"]
        assert "降息释放宽松信号" not in calls[2]["messages"][0]["content"]

    async def test_invalid_stage_output_is_repaired_once(self, monkeypatch):
        _stub_news(monkeypatch, _news())
        calls = []

        async def _flaky_event(**kwargs):
            prompt = kwargs["messages"][0]["content"]
            stage = _stage_from_prompt(prompt)
            calls.append((stage, len(kwargs["messages"])))
            if stage == "event_extraction" and len(calls) == 1:
                return _resp('{"triggers": [{"evidence": "缺少 event"}]}')
            return _resp(json.dumps(_stage_payload(stage), ensure_ascii=False))

        monkeypatch.setattr(analysis_chain, "async_chat_completion", _flaky_event)
        result = await analyze_bond_yield_async(news_id=1)

        event_stage = result["analysis_process"]["stages"][0]
        assert event_stage["attempts"] == 2
        assert calls[0] == ("event_extraction", 1)
        assert calls[1][0] == "event_extraction"
        assert calls[1][1] == 3

    async def test_failed_chain_resumes_from_checkpoint(self, monkeypatch):
        _stub_news(monkeypatch, _news())
        event_calls = 0
        factor_calls = 0

        async def _flaky_factor(**kwargs):
            nonlocal event_calls, factor_calls
            prompt = kwargs["messages"][0]["content"]
            stage = _stage_from_prompt(prompt)
            if stage == "event_extraction":
                event_calls += 1
            elif stage == "factor_linking":
                factor_calls += 1
                if factor_calls == 1:
                    raise RuntimeError("factor stage temporary failure")
            return _resp(json.dumps(_stage_payload(stage), ensure_ascii=False))

        monkeypatch.setattr(analysis_chain, "async_chat_completion", _flaky_factor)

        with pytest.raises(AnalysisError, match="factor_linking LLM API调用失败"):
            await analyze_bond_yield_async(news_id=1)

        result = await analyze_bond_yield_async(news_id=1)
        assert result["direction"] == "positive"
        assert event_calls == 1
        assert factor_calls == 2

    async def test_process_response_strips_large_process_but_saves_it(self, monkeypatch):
        conn = MagicMock()

        class _ConnContext:
            def __enter__(self):
                return conn

            def __exit__(self, *args):
                return False

        saved = {}

        def _save(**kwargs):
            saved.update(kwargs)

        class _Processor:
            def __init__(self, model_name):
                self.model_name = model_name

            def process_analysis_result(self, **kwargs):
                return True

        async def _analyze(news_id, model_name=None, force_restart=False):
            return {
                "direction": "positive",
                "horizon": "短期",
                "reason": "理由",
                "factors": [],
                "analysis_process": {"version": "v1", "stages": []},
            }

        monkeypatch.setattr(analyzer, "get_db_connection", lambda: _ConnContext())
        monkeypatch.setattr(analyzer, "analyze_bond_yield_async", _analyze)
        monkeypatch.setattr(analyzer.DBOperations, "save_analysis_result", _save)
        monkeypatch.setattr(analyzer, "AnalysisResultProcessor", _Processor)

        result = await analyzer.process_single_news_analysis(1)

        assert result["success"] is True
        assert "analysis_process" not in result["analysis"]
        assert saved["analysis_result"]["analysis_process"]["version"] == "v1"
        conn.commit.assert_called_once()
        conn.rollback.assert_not_called()

    async def test_force_restart_discards_incomplete_checkpoint(self, monkeypatch):
        _stub_news(monkeypatch, _news())
        event_calls = 0
        factor_calls = 0

        async def _flaky_factor(**kwargs):
            nonlocal event_calls, factor_calls
            prompt = kwargs["messages"][0]["content"]
            stage = _stage_from_prompt(prompt)
            if stage == "event_extraction":
                event_calls += 1
            elif stage == "factor_linking":
                factor_calls += 1
                if factor_calls == 1:
                    raise RuntimeError("factor stage temporary failure")
            return _resp(json.dumps(_stage_payload(stage), ensure_ascii=False))

        monkeypatch.setattr(analysis_chain, "async_chat_completion", _flaky_factor)

        with pytest.raises(AnalysisError):
            await analyze_bond_yield_async(news_id=1)

        await analyze_bond_yield_async(news_id=1, force_restart=True)
        assert event_calls == 2
