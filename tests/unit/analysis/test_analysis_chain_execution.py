"""核对分析阶段顺序、输入、用量和失败中止行为。"""

from copy import deepcopy
from unittest.mock import MagicMock, call

import pytest

from backend.analysis import analysis_chain as chain


@pytest.fixture
def stages(monkeypatch):
    calls = []
    outputs = {
        chain.EVENT_STAGE: {"events": [{"type": "policy"}]},
        chain.FACTOR_STAGE: {
            "factors": [{"code": " F1 ", "strength": 0.5}, {"code": "F1"}, {"code": ""}]
        },
        chain.DECISION_STAGE: {"direction": "down", "horizon": "short", "reason": "fixture"},
    }
    monkeypatch.setattr(chain, "build_event_extraction_prompt", lambda *args: ("event", args))
    monkeypatch.setattr(
        chain, "build_factor_linking_prompt", lambda *args: ("factor", deepcopy(args))
    )
    monkeypatch.setattr(chain, "build_decision_prompt", lambda *args: ("decision", deepcopy(args)))
    monkeypatch.setattr(chain, "get_factor_prompt_text", lambda: "fixture factor definitions")

    async def run(**kwargs):
        calls.append(kwargs)
        return deepcopy(outputs[kwargs["stage"]]), {"total_tokens": 7, "attempts": 1}

    monkeypatch.setattr(chain, "_run_structured_stage", run)
    return calls, outputs


async def test_stages_pass_only_prior_outputs_and_keep_public_result(stages):
    calls, outputs = stages
    result = await chain._execute_chain(
        news_info={
            "news_id": 7,
            "title": "fixture",
            "content": "test-only",
            "publish_date": "2026-12-11",
        },
        model_name="unit",
        provider_model="unit",
    )
    assert [c["stage"] for c in calls] == [
        chain.EVENT_STAGE,
        chain.FACTOR_STAGE,
        chain.DECISION_STAGE,
    ]
    assert calls[1]["prompt"][1][3] == outputs[chain.EVENT_STAGE]
    assert calls[2]["prompt"][1][2:] == (outputs[chain.EVENT_STAGE], outputs[chain.FACTOR_STAGE])
    assert len({c["run_id"] for c in calls}) == 1
    assert result["direction"] == "down" and result["factors"] == [{"code": "F1", "strength": 0.5}]
    stages = result["analysis_process"]["stages"]
    assert [s["key"] for s in stages] == [
        chain.EVENT_STAGE,
        chain.FACTOR_STAGE,
        chain.DECISION_STAGE,
    ]
    assert stages[1]["output"] == outputs[chain.FACTOR_STAGE]
    assert all(s["status"] == "completed" and s["total_tokens"] == 7 for s in stages)


@pytest.mark.parametrize(
    "failed_stage", [chain.EVENT_STAGE, chain.FACTOR_STAGE, chain.DECISION_STAGE]
)
async def test_stage_failure_stops_following_calls_and_preserves_input(
    stages, monkeypatch, failed_stage
):
    calls, outputs = stages

    async def run(**kwargs):
        calls.append(kwargs)
        if kwargs["stage"] == failed_stage:
            raise chain.AnalysisError("labelled fixture failure")
        return deepcopy(outputs[kwargs["stage"]]), {"attempts": 1}

    monkeypatch.setattr(chain, "_run_structured_stage", run)
    initial = {
        "news_id": 7,
        "title": "fixture",
        "content": "fixture",
        "publish_date": "2026-12-11",
    }
    saved = deepcopy(initial)
    with pytest.raises(chain.AnalysisError, match="fixture failure"):
        await chain._execute_chain(news_info=initial, model_name="unit", provider_model="unit")
    order = [chain.EVENT_STAGE, chain.FACTOR_STAGE, chain.DECISION_STAGE]
    assert [c["stage"] for c in calls] == order[: order.index(failed_stage) + 1]
    assert initial == saved


def test_long_model_lock_is_bounded_and_distinct():
    long_model = "test-model-" * 10
    assert len(chain._lock_name(42, long_model)) == 64
    assert chain._lock_name(42, long_model) != chain._lock_name(43, long_model)


async def test_named_lock_releases_on_same_connection_after_stage_failure(monkeypatch):
    connection = MagicMock()
    monkeypatch.setattr(chain, "get_db_connection", lambda: connection)
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (1,)
    failure = ValueError("验证失败")
    with pytest.raises(ValueError) as error:
        async with chain.news_analysis_lock(17, "test"):
            raise failure
    assert error.value is failure
    name = chain._lock_name(17, "test")
    assert cursor.execute.call_args_list == [
        call("SELECT GET_LOCK(%s, 5)", (name,)),
        call("SELECT RELEASE_LOCK(%s)", (name,)),
    ]
    connection.__exit__.assert_called_once()


async def test_contended_lock_does_not_release_another_workers_lock(monkeypatch):
    connection = MagicMock()
    monkeypatch.setattr(chain, "get_db_connection", lambda: connection)
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = (0,)
    with pytest.raises(chain.AnalysisError, match="另一个新闻分析任务"):
        async with chain.news_analysis_lock(42, "busy"):
            pytest.fail("未持有锁时不能执行分析")
    assert cursor.execute.call_count == 1
