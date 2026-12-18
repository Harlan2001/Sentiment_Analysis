from __future__ import annotations

from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from backend.strategy.p7_contracts import (
    FORMAL_EVIDENCE_KEYS,
    BacktestEvidence,
    CapabilityEvidence,
    CapabilityState,
    ExecutionClass,
    IntelligenceReference,
    StrategyInstrumentCapability,
    StrategyRequirement,
)
from backend.strategy.p7_service import (
    assess_backtest,
    build_intelligence_package,
    content_hash,
    get_capability,
    preflight,
)


def requirement() -> StrategyRequirement:
    return StrategyRequirement(
        usage="development_test",
        name="T主力研究策略",
        research_objective="研究利率趋势信号",
        instrument_code="FCT_T_MAIN",
        asset_scope="china_government_bond_futures",
        direction="long_short",
        capital_amount=1_000_000,
        capital_currency="CNY",
        start_date="2024-01-01",
        end_date="2024-12-31",
        signal_rules=["仅使用当时可用的均线"],
        position_rules=["最多一手"],
        exit_rules=["反向信号平仓"],
    )


def test_capability_registry_does_not_upgrade_whitelist_or_alias():
    main = get_capability("FCT_T_MAIN")
    alias = get_capability("100040")
    unknown = get_capability("UNREGISTERED")

    assert main.state == CapabilityState.BASIC_VALIDATED
    assert main.legacy_generation_enabled is True
    assert main.formal_backtest_enabled is False
    assert alias.state == CapabilityState.CONFIGURED
    assert alias.alias_of == "FCT_T_MAIN"
    assert alias.formal_backtest_enabled is False
    assert unknown.state == CapabilityState.NOT_ENABLED
    assert "不能静默替换" in unknown.rejection_reasons[0]


def test_curves_yield_points_and_continuous_contracts_are_not_formal_tools():
    assert get_capability("CREDIT_CURVE_10Y").instrument_kind == "research_indicator"
    assert get_capability("UST_10Y").instrument_kind == "research_indicator"
    assert get_capability("FCT_T_MAIN").instrument_kind == "continuous_series"
    for code in ("CREDIT_CURVE_10Y", "UST_10Y", "FCT_T_MAIN"):
        assert preflight(code, ExecutionClass.FORMAL)["allowed"] is False


def test_formal_state_requires_complete_independent_evidence():
    with pytest.raises(ValidationError, match="missing evidence"):
        StrategyInstrumentCapability(
            instrument_code="BOND-1",
            label="具体债券",
            asset_scope="china_government_bond",
            instrument_kind="specific_bond",
            market="CIBM",
            currency="CNY",
            state="formal_research_backtest",
            formal_backtest_enabled=True,
        )


def test_intelligence_package_uses_cutoff_deduplicates_and_marks_exclusions():
    cutoff = datetime(2024, 1, 2, tzinfo=timezone.utc)
    accepted = IntelligenceReference(
        reference_type="market_data",
        reference_id="curve-1",
        version="v1",
        available_at=datetime(2024, 1, 1),
        quality_state="qualified",
        eligible=True,
    )
    future = IntelligenceReference(
        reference_type="qualified_forecast",
        reference_id="forecast-1",
        version="v1",
        available_at=datetime(2024, 1, 3, tzinfo=timezone.utc),
        quality_state="qualified",
        eligible=True,
    )
    unqualified = IntelligenceReference(
        reference_type="factor_application",
        reference_id="factor-1",
        version="v2",
        available_at=datetime(2024, 1, 1, tzinfo=timezone.utc),
        quality_state="testing",
        eligible=False,
    )

    package = build_intelligence_package(
        requirement(), [accepted, accepted, future, unqualified], data_cutoff=cutoff
    )

    assert len(package.facts) == 1
    assert len(package.excluded_references) == 2
    assert package.forecasts == []
    assert "过去真实发出过交易信号" in package.limitations[0]


def test_strategy_content_hash_is_deterministic_and_changes_with_code():
    first = content_hash(requirement(), "intel-v1", "self.Buy('x', 1)")
    second = content_hash(requirement(), "intel-v1", "self.Buy('x', 1)")
    changed = content_hash(requirement(), "intel-v1", "self.Sell('x', 1)")
    assert first == second
    assert first != changed


def test_zero_trade_requires_explicit_reason_and_ledger_count_is_consistent():
    with pytest.raises(ValidationError, match="explicit reason"):
        BacktestEvidence(
            usage="development_test",
            instrument_code="FCT_T_MAIN",
            data_snapshot_version="prices-v1",
            trade_count=0,
            order_count=0,
        )
    with pytest.raises(ValidationError, match="transaction ledger"):
        BacktestEvidence(
            usage="development_test",
            instrument_code="FCT_T_MAIN",
            data_snapshot_version="prices-v1",
            trade_count=1,
            order_count=1,
        )


def test_loss_is_not_technical_failure_and_formal_quality_remains_blocked():
    evidence = BacktestEvidence(
        usage="development_test",
        instrument_code="FCT_T_MAIN",
        data_snapshot_version="prices-v1",
        trade_count=0,
        order_count=0,
        zero_trade_reason="no_signal",
        realized_pnl=-10,
    )
    assessment = assess_backtest(
        get_capability("FCT_T_MAIN"), ExecutionClass.EXPERIMENTAL, evidence
    )
    assert assessment.technical_status == "rejected"
    assert assessment.performance_state == "not_assessable"
    assert assessment.research_quality == "insufficient_evidence"
    assert assessment.formal_result is False


def test_fixture_and_client_evidence_cannot_grant_a_formal_result():
    observed_at = datetime(2026, 12, 1, tzinfo=timezone.utc)
    capability = StrategyInstrumentCapability(
        instrument_code="BOND-REAL-1",
        label="已独立验证的具体债券夹具",
        asset_scope="china_government_bond",
        instrument_kind="specific_bond",
        market="CIBM",
        currency="CNY",
        state="formal_research_backtest",
        formal_backtest_enabled=True,
        evidence=[
            CapabilityEvidence(
                usage="development_test",
                key=key,
                passed=True,
                source=f"fixture://{key}",
                observed_at=observed_at,
                version="v1",
            )
            for key in FORMAL_EVIDENCE_KEYS
        ],
    )
    evidence = BacktestEvidence(
        usage="development_test",
        instrument_code="BOND-REAL-1",
        initial_capital=1_000_000,
        capital_currency="CNY",
        data_snapshot_version="prices-v1",
        cost_model_version="cost-v1",
        fill_model_version="fill-v1",
        settlement_model_version="settlement-v1",
        accounting_model_version="accounting-v1",
        external_service_version="dream-fixture-v1",
        external_task_id="task-1",
        trade_count=0,
        order_count=0,
        zero_trade_reason="no_signal",
        equity_curve=[
            {
                "observed_at": observed_at,
                "currency": "CNY",
                "equity": 1_000_000,
                "cash": 1_000_000,
                "market_value": 0,
            }
        ],
        raw_log_reference="fixture://log/1",
    )

    assessment = assess_backtest(capability, ExecutionClass.FORMAL, evidence)

    assert assessment.technical_status == "rejected"
    assert assessment.research_quality == "insufficient_evidence"
    assert assessment.performance_state == "not_assessable"
    assert assessment.formal_result is False
    assert assessment.formal_status == "blocked"
