"""Fixed three-stage execution keeps ordering, state, usage and fail-fast semantics."""

from copy import deepcopy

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
        "model_name": "unit",
        "provider_model": "unit",
        "run_id": "unit",
        "stage_meta": {},
    }
    saved = deepcopy(initial)
    with pytest.raises(chain.AnalysisError, match="fixture failure"):
        await chain._run_stages(initial)
    order = [chain.EVENT_STAGE, chain.FACTOR_STAGE, chain.DECISION_STAGE]
    assert [c["stage"] for c in calls] == order[: order.index(failed_stage) + 1]
    assert initial == saved
