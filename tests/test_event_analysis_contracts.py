from __future__ import annotations

from datetime import datetime

import pytest

from backend.event_analysis.contracts import AssetImpact, ContractError, NormalizedEvent
from backend.event_analysis.service import _event_keys


def _impact(
    asset: str, metric: str, direction: str, effect: str, instrument: str = "ALL"
) -> AssetImpact:
    return AssetImpact.from_payload(
        asset,
        {
            "instrument_id": instrument,
            "target_metric": metric,
            "target_direction": direction,
            "market_effect": effect,
            "analysis_state": "impact_identified",
            "horizon": "short",
            "strength": 0.6,
            "confidence": 0.7,
            "reason": "测试",
            "transmission_path": ["事件", "指标"],
            "decomposition": {},
            "invalidations": ["条件逆转"],
            "evidence_refs": ["E1"],
        },
    )


def test_deterministic_financial_direction_rules():
    assert _impact("credit", "credit_spread", "down", "bullish").market_effect == "bullish"
    assert _impact("futures", "futures_price", "up", "bullish").market_effect == "bullish"
    assert _impact("ust", "yield", "up", "bearish").market_effect == "bearish"

    with pytest.raises(ContractError, match="信用利差"):
        _impact("credit", "credit_spread", "up", "bullish")
    with pytest.raises(ContractError, match="持仓结构"):
        _impact("futures", "position_change", "up", "bullish")


def test_missing_impact_is_not_neutral():
    with pytest.raises(ContractError, match="不得伪装"):
        AssetImpact.from_payload(
            "cgb",
            {
                "instrument_id": "10Y",
                "target_metric": "yield",
                "target_direction": "flat",
                "market_effect": "neutral",
                "analysis_state": "insufficient_evidence",
            },
        )

    with pytest.raises(ContractError, match="必须使用 flat/neutral"):
        AssetImpact.from_payload(
            "cgb",
            {
                "instrument_id": "10Y",
                "target_metric": "yield",
                "target_direction": None,
                "market_effect": None,
                "analysis_state": "no_significant_impact",
            },
        )


def test_instrument_ids_are_normalized_and_restricted():
    impact = _impact("ust", "yield", "down", "bullish", "US_2Y")
    assert impact.instrument_id == "2Y"

    assert _impact("ust", "yield", "down", "bullish", "US_5Y").instrument_id == "5Y"

    with pytest.raises(ContractError, match="instrument_id"):
        _impact("ust", "yield", "down", "bullish", "US_4Y")

    with pytest.raises(ContractError, match="instrument_id"):
        _impact("credit", "credit_spread", "down", "bullish", "US_IG_CREDIT")


def test_event_key_deduplicates_formatting_but_keeps_material_dates_separate():
    base = dict(
        event_type="central_bank_decision",
        fact_state="fact",
        summary="央行公布利率决定",
        event_time_precision="day",
        family_title="央行利率决定",
        is_material_update=False,
    )
    first = NormalizedEvent(canonical_title="央行：公布利率决定", event_time=datetime(2026, 11, 1), **base)
    duplicate = NormalizedEvent(canonical_title="央行 公布利率决定", event_time=datetime(2026, 11, 1), **base)
    update = NormalizedEvent(canonical_title="央行 公布利率决定", event_time=datetime(2026, 12, 1), **base)

    first_event, first_family = _event_keys(first)
    duplicate_event, duplicate_family = _event_keys(duplicate)
    update_event, update_family = _event_keys(update)
    assert duplicate_event == first_event
    assert duplicate_family == first_family == update_family
    assert update_event != first_event
