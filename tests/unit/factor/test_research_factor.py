from __future__ import annotations

import pytest

from backend.factor.research_factor import (
    FactorRuleError,
    build_review_input,
    find_direct_conflicts,
    independent_evaluation,
    match_standard_factor,
    may_auto_publish,
    validate_namespace,
    validate_transition,
    validate_transmission,
)


def test_public_factor_can_match_multiple_assets_but_asset_namespace_is_isolated():
    definitions = [
        {
            "id": 7,
            "stable_key": "public.monetary_easing",
            "standard_name": "货币政策宽松",
            "namespace": "public",
            "status": "active",
            "aliases": [
                {"alias_text": "联储下调政策利率", "fact_state_scope": "fact"},
                {"alias_text": "美联储降息预期", "fact_state_scope": "market_expectation"},
            ],
        }
    ]
    for asset in ("cgb", "credit", "futures", "ust"):
        result = match_standard_factor(
            "联储下调政策利率", fact_state="fact", asset_scope=asset, definitions=definitions
        )
        assert result.factor_id == 7
        assert result.mapping_basis == "approved_alias"

    # 事实和预期不能只因文字接近就合并。
    result = match_standard_factor(
        "美联储降息预期", fact_state="fact", asset_scope="ust", definitions=definitions
    )
    assert result.state == "candidate"

    validate_namespace("credit.rating", "credit")
    with pytest.raises(FactorRuleError, match="只能用于 credit"):
        validate_namespace("credit.rating", "ust")


def test_review_input_isolated_and_conflict_cannot_publish():
    extraction = {
        "id": 11,
        "raw_factor_label": "拍卖尾部偏弱",
        "raw_category": "SUPPLY",
        "fact_state": "fact",
        "asset_scope": "ust",
        "instrument_id": "UST_10Y",
        "target_metric": "yield",
        "horizon": "1D-1W",
        "driver": "投标需求偏弱",
        "evidence_ids": [3],
        "suggested_factor_id": 99,
        "mapping_basis": "extractor_guess",
        "extraction_reasoning": "不应进入审核输入",
    }
    isolated = build_review_input(extraction)
    assert isolated["raw_factor_label"] == "拍卖尾部偏弱"
    assert "suggested_factor_id" not in isolated
    assert "mapping_basis" not in isolated
    assert "extraction_reasoning" not in isolated
    assert may_auto_publish("approved", True)
    assert not may_auto_publish("conflict", True)
    assert not may_auto_publish("approved", False)


def test_lifecycle_requires_review_and_merge_target():
    validate_transition("candidate", "reviewing")
    validate_transition("reviewing", "active")
    with pytest.raises(FactorRuleError):
        validate_transition("candidate", "active")
    with pytest.raises(FactorRuleError, match="目标因子"):
        validate_transition("active", "merged")
    validate_transition("active", "merged", merged_into_factor_id=9)


def test_only_comparable_opposite_directions_are_direct_conflicts():
    base = {
        "asset_scope": "ust",
        "instrument_id": "UST_10Y",
        "target_metric": "yield",
        "horizon": "1D-1W",
    }
    rows = [
        {"id": 1, **base, "target_direction": "up"},
        {"id": 2, **base, "target_direction": "down"},
        {"id": 3, **base, "target_metric": "total_return", "target_direction": "up"},
        {"id": 4, **base, "asset_scope": "cgb", "target_direction": "down"},
        {"id": 5, **base, "horizon": "1M-3M", "target_direction": "down"},
    ]
    assert find_direct_conflicts(rows) == [(1, 2)]


def test_three_evaluation_dimensions_never_fill_each_other():
    result = independent_evaluation(
        event_importance={"level": "high"},
        activity={"deduplicated_event_count": 8, "window": "30d"},
    )
    assert result["event_importance"] == {"level": "high"}
    assert result["activity"]["deduplicated_event_count"] == 8
    assert result["historical_effectiveness"] == {
        "status": "insufficient_evidence",
        "sample_count": 0,
    }


def test_transmission_keeps_inference_and_validation_semantics_separate():
    validate_transmission(
        {
            "relation_type": "indirect",
            "inference_type": "mechanism",
            "mechanism": "美债收益率通过中美利差影响国内利率约束",
            "validation_status": "hypothesis",
        }
    )
    with pytest.raises(FactorRuleError, match="统计关联"):
        validate_transmission(
            {
                "relation_type": "common_driver",
                "inference_type": "statistical_association",
                "mechanism": "共同风险偏好",
                "validation_status": "case_supported",
            }
        )

