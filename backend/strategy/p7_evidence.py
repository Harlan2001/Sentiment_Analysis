"""Independent ledger and provenance gates; client assertions cannot grant a pass."""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from decimal import Decimal

from backend.strategy.p7_contracts import (
    BacktestAssessment,
    BacktestEvidence,
    CapabilityState,
    ExecutionClass,
    StrategyInstrumentCapability,
    StrategyStages,
)

REQUIRED_PROOFS = {"prices", "rolls", "fills", "costs", "slippage", "margin", "settlement"}


def evidence_digest(evidence: BacktestEvidence) -> str:
    return hashlib.sha256(evidence.model_dump_json().encode()).hexdigest()


def _utc(value: datetime) -> datetime:
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def _near(left, right) -> bool:
    return (
        left is not None
        and right is not None
        and abs(Decimal(str(left)) - Decimal(str(right))) <= Decimal("0.000001")
    )


def ledger_errors(evidence: BacktestEvidence) -> list[str]:
    errors = []
    if not all(
        (
            evidence.cost_model_version,
            evidence.fill_model_version,
            evidence.settlement_model_version,
            evidence.accounting_model_version,
        )
    ):
        errors.append("missing_cost_fill_settlement_accounting_versions")
    if not all(
        (
            evidence.initial_capital,
            evidence.capital_currency,
            evidence.raw_log_reference,
            evidence.strategy_content_hash,
            evidence.execution_fingerprint,
            evidence.backtest_started_at,
            evidence.backtest_ended_at,
        )
    ):
        errors.append("missing_capital_window_code_or_execution_provenance")
    if len(evidence.equity_curve) < 2 or len(evidence.daily_settlements) < 2:
        errors.append("insufficient_equity_or_settlement_observations")
    orders = {o.get("order_id"): o for o in evidence.orders}
    if len(orders) != evidence.order_count or None in orders:
        errors.append("invalid_order_ledger")
    if len({t.order_id for t in evidence.transactions}) != len(evidence.transactions):
        errors.append("partial_fill_accounting_not_supported")
    for trade in evidence.transactions:
        order = orders.get(trade.order_id)
        if (
            not order
            or order.get("status") != "filled"
            or order.get("instrument_code") != trade.instrument_code
        ):
            errors.append("fill_not_bound_to_order")
        if (
            trade.currency != evidence.capital_currency
            or trade.fill_model_version != evidence.fill_model_version
        ):
            errors.append("fill_currency_or_model_mismatch")
        if (
            evidence.backtest_started_at
            and evidence.backtest_ended_at
            and not (
                _utc(evidence.backtest_started_at)
                <= _utc(trade.signal_at)
                < _utc(trade.filled_at)
                <= _utc(evidence.backtest_ended_at)
            )
        ):
            errors.append("fill_outside_window_or_same_signal_time")
    if not _near(evidence.fees, sum(t.fee for t in evidence.transactions)):
        errors.append("fee_total_mismatch")
    if not _near(evidence.slippage_cost, sum(t.slippage_cost for t in evidence.transactions)):
        errors.append("slippage_total_mismatch")
    previous_cash = evidence.initial_capital
    previous_at = None
    for settlement in evidence.daily_settlements:
        if (
            previous_at
            and _utc(settlement.settled_at) <= previous_at
            or settlement.currency != evidence.capital_currency
            or settlement.settlement_model_version != evidence.settlement_model_version
            or not _near(previous_cash, settlement.cash_before)
            or not _near(settlement.cash_after, settlement.cash_before + settlement.realized_pnl)
        ):
            errors.append("settlement_chain_mismatch")
        previous_cash, previous_at = settlement.cash_after, _utc(settlement.settled_at)
    previous_at = None
    for point in evidence.equity_curve:
        if (
            previous_at
            and _utc(point.observed_at) <= previous_at
            or point.currency != evidence.capital_currency
            or not _near(point.equity, point.cash + point.market_value)
            or point.margin_used is None
            or point.margin_used < 0
            or point.margin_used > point.equity
        ):
            errors.append("equity_or_margin_mismatch")
        previous_at = _utc(point.observed_at)
    if evidence.equity_curve:
        if not _near(evidence.ending_equity, evidence.equity_curve[-1].equity):
            errors.append("ending_equity_mismatch")
    if (
        not _near(previous_cash, evidence.ending_equity)
        or evidence.initial_capital is None
        or evidence.ending_equity is None
        or not _near(evidence.realized_pnl, evidence.ending_equity - evidence.initial_capital)
    ):
        errors.append("net_settled_pnl_mismatch")
    if evidence.trade_count == 0 and evidence.zero_trade_reason.value != "no_signal":
        errors.append("zero_trade:" + evidence.zero_trade_reason.value)
    return sorted(set(errors))


def assess_execution(
    capability: StrategyInstrumentCapability,
    execution_class: ExecutionClass,
    evidence: BacktestEvidence,
    *,
    verified_receipts: frozenset[str] = frozenset(),
    verified_formal_receipts: frozenset[str] = frozenset(),
    stages: StrategyStages | None = None,
) -> BacktestAssessment:
    state = stages.model_copy(deep=True) if stages else StrategyStages()
    digest = evidence_digest(evidence)
    trusted_execution = digest in verified_receipts and state.sandbox == "succeeded"
    reasons = ledger_errors(evidence)
    if state.generation != "succeeded" or state.code_review != "passed":
        reasons.append("generation_or_code_review_not_passed")
    if not trusted_execution:
        reasons.append("missing_verified_sandbox_execution")
    if evidence.instrument_code != capability.instrument_code:
        reasons.append("instrument_mismatch")
    experiment = trusted_execution and not reasons
    formal_reasons = []
    proofs = {p.kind: p for p in evidence.proofs}
    formal_reasons.extend(
        "missing_trading_evidence:" + kind for kind in sorted(REQUIRED_PROOFS - set(proofs))
    )
    if len(proofs) != len(evidence.proofs):
        formal_reasons.append("duplicate_evidence_kind")
    if any(p.available_at > p.retrieved_at for p in evidence.proofs):
        formal_reasons.append("invalid_evidence_availability")
    if "development_test" in evidence.model_dump_json().lower() or any(
        marker in text.lower()
        for text in [
            *evidence.evidence_references,
            evidence.raw_log_reference or "",
            *[p.source for p in evidence.proofs],
        ]
        for marker in ("fixture", "development_test")
    ):
        formal_reasons.append("development_test_is_never_formal")
    if (
        not capability.formal_backtest_enabled
        or capability.state != CapabilityState.FORMAL_RESEARCH_BACKTEST
    ):
        formal_reasons.append("instrument_formal_capability_blocked")
    if digest not in verified_formal_receipts:
        formal_reasons.append("missing_independent_trading_evidence_verification")
    formal = bool(execution_class == ExecutionClass.FORMAL and experiment and not formal_reasons)
    state.experimental_backtest = "passed" if experiment else "blocked"
    state.formal_backtest = "passed" if formal else "blocked"
    technical = "succeeded" if trusted_execution else "rejected"
    if state.sandbox in {"failed", "timed_out"}:
        technical = "failed"
        state.experimental_backtest = "failed"
    pnl = evidence.realized_pnl if experiment else None
    performance = (
        "not_assessable"
        if pnl is None
        else "profitable"
        if pnl > 0
        else "loss_making"
        if pnl < 0
        else "flat"
    )
    return BacktestAssessment(
        usage=evidence.usage,
        stages=state,
        experimental_status=state.experimental_backtest,
        formal_status=state.formal_backtest,
        technical_status=technical,
        research_quality="formal"
        if formal
        else "experimental"
        if experiment
        else "insufficient_evidence",
        performance_state=performance,
        reproducible=bool(experiment),
        formal_result=formal,
        reasons=sorted(set(reasons + formal_reasons)),
        limitations=[
            *capability.limitations,
            "generation_review_execution_and_backtests_are_separate",
            "experimental_pass_is_not_formal",
            "no_paid_service_called_by_assessment",
        ],
    )
