"""Deterministic P7 capability, intelligence and result gates."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Iterable

from backend.strategy.p7_contracts import (
    BacktestAssessment,
    BacktestEvidence,
    CapabilityState,
    ExecutionClass,
    IntelligenceReference,
    StrategyInstrumentCapability,
    StrategyIntelligencePackage,
    StrategyRequirement,
    ZeroTradeReason,
)


def _capability(
    code: str,
    label: str,
    asset_scope: str,
    kind: str,
    state: CapabilityState,
    *,
    market: str,
    currency: str,
    legacy: bool = False,
    alias_of: str | None = None,
    limitations: list[str] | None = None,
) -> StrategyInstrumentCapability:
    reasons = list(limitations or [])
    if state != CapabilityState.FORMAL_RESEARCH_BACKTEST:
        reasons = reasons or ["尚未形成完整、可复核的交易级数据与外部运行证据"]
    return StrategyInstrumentCapability(
        instrument_code=code,
        label=label,
        asset_scope=asset_scope,  # type: ignore[arg-type]
        instrument_kind=kind,  # type: ignore[arg-type]
        alias_of=alias_of,
        market=market,
        currency=currency,
        state=state,
        research_enabled=True,
        legacy_generation_enabled=legacy,
        formal_backtest_enabled=False,
        limitations=reasons,
        rejection_reasons=reasons,
    )

_CAPABILITIES = {
    item.instrument_code: item
    for item in (
        _capability("FCT_T_MAIN", "中金所10年期国债期货连续研究序列", "china_government_bond_futures", "continuous_series", CapabilityState.BASIC_VALIDATED, market="CFFEX", currency="CNY", legacy=True, limitations=["存在非零成交历史记录，但缺少逐时点具体合约映射、换月、成本、保证金和逐日结算的完整独立证据"]),
        _capability("100040", "FCT_T_MAIN兼容别名", "china_government_bond_futures", "continuous_series", CapabilityState.CONFIGURED, market="CFFEX", currency="CNY", legacy=True, alias_of="FCT_T_MAIN", limitations=["仅为兼容别名，不继承FCT_T_MAIN的基础验证证据"]),
        _capability("FCT_TS_MAIN", "中金所2年期国债期货连续研究序列", "china_government_bond_futures", "continuous_series", CapabilityState.CONFIGURED, market="CFFEX", currency="CNY", legacy=True, limitations=["连续序列不能直接成交，缺少具体合约与换月证据"]),
        _capability("FCT_TL_MAIN", "中金所30年期国债期货连续研究序列", "china_government_bond_futures", "continuous_series", CapabilityState.CONFIGURED, market="CFFEX", currency="CNY", legacy=True, limitations=["连续序列不能直接成交，缺少具体合约与换月证据"]),
        _capability("IBK_G10Y_ACTV", "银行间10Y国债活跃券别名", "china_government_bond", "active_bond_alias", CapabilityState.CONFIGURED, market="CIBM", currency="CNY", legacy=True, limitations=["活跃券别名不是版本固定的具体债券，缺少完整成交、成本和现金流核算证据"]),
        _capability("IBK_CDB10_ACTV", "银行间10Y国开活跃券别名", "china_government_bond", "active_bond_alias", CapabilityState.CONFIGURED, market="CIBM", currency="CNY", legacy=True, limitations=["活跃券别名不是版本固定的具体债券，缺少完整成交、成本和现金流核算证据"]),
        _capability("CREDIT_CURVE_10Y", "10Y整体信用曲线", "credit_bond", "research_indicator", CapabilityState.NOT_ENABLED, market="CIBM", currency="CNY", limitations=["整体收益率或利差曲线是研究指标，不是可交易债券"]),
        _capability("UST_2Y", "美债2Y收益率期限点", "us_treasury", "research_indicator", CapabilityState.NOT_ENABLED, market="UST", currency="USD", limitations=["收益率期限点不是具体债券或获准交易工具"]),
        _capability("UST_10Y", "美债10Y收益率期限点", "us_treasury", "research_indicator", CapabilityState.NOT_ENABLED, market="UST", currency="USD", limitations=["收益率期限点不是具体债券或获准交易工具"]),
        _capability("UST_30Y", "美债30Y收益率期限点", "us_treasury", "research_indicator", CapabilityState.NOT_ENABLED, market="UST", currency="USD", limitations=["收益率期限点不是具体债券或获准交易工具"]),
    )
}


def list_capabilities() -> list[StrategyInstrumentCapability]:
    return [item.model_copy(deep=True) for item in _CAPABILITIES.values()]


def get_capability(code: str) -> StrategyInstrumentCapability:
    normalized = code.strip().upper()
    if normalized not in _CAPABILITIES:
        return _capability(normalized, normalized, "china_government_bond", "research_indicator", CapabilityState.NOT_ENABLED, market="UNKNOWN", currency="CNY", limitations=["标的尚未登记，不能静默替换为其他标的"])
    return _CAPABILITIES[normalized].model_copy(deep=True)


def preflight(code: str, execution_class: ExecutionClass) -> dict[str, object]:
    capability = get_capability(code)
    allowed = capability.research_enabled
    reasons: list[str] = []
    if execution_class == ExecutionClass.FORMAL:
        allowed = capability.formal_backtest_enabled and capability.state == CapabilityState.FORMAL_RESEARCH_BACKTEST
        reasons = [] if allowed else list(capability.rejection_reasons)
    elif execution_class == ExecutionClass.EXPERIMENTAL:
        allowed = capability.legacy_generation_enabled or capability.state in {CapabilityState.BASIC_VALIDATED, CapabilityState.CONFIGURED}
        if not allowed:
            reasons = ["该标的没有实验执行配置；仍可查看研究信息"]
    return {
        "allowed": allowed,
        "business_status": "allowed" if allowed else "capability_rejected",
        "execution_class": execution_class,
        "capability": capability,
        "reasons": reasons,
        "downstream_action": None,
    }


def validate_capability_transition(candidate: StrategyInstrumentCapability) -> list[str]:
    current = get_capability(candidate.instrument_code)
    order = list(CapabilityState)
    errors: list[str] = []
    if order.index(candidate.state) > order.index(current.state) + 1:
        errors.append("能力状态不能跳级")
    if candidate.alias_of and candidate.state == CapabilityState.FORMAL_RESEARCH_BACKTEST:
        errors.append("别名不能借用被指向标的的证据升级正式能力")
    if candidate.state == CapabilityState.FORMAL_RESEARCH_BACKTEST and not candidate.formal_backtest_enabled:
        errors.append("正式状态必须显式开启 formal_backtest_enabled")
    return errors


def build_intelligence_package(
    requirement: StrategyRequirement,
    references: Iterable[IntelligenceReference],
    *,
    data_cutoff: datetime,
    token_budget: int = 6000,
) -> StrategyIntelligencePackage:
    included: dict[str, list[IntelligenceReference]] = {
        "facts": [], "research_judgments": [], "historical_statistics": [],
        "forecasts": [], "portfolio_constraints": [], "user_assumptions": [],
    }
    excluded: list[IntelligenceReference] = []
    routing = {
        "market_data": "facts", "event_evidence": "facts", "factor_application": "research_judgments",
        "historical_research": "historical_statistics", "qualified_forecast": "forecasts",
        "portfolio_risk": "portfolio_constraints", "user_assumption": "user_assumptions",
    }
    seen: set[tuple[str, str, str]] = set()
    normalized_cutoff = _as_utc(data_cutoff)
    for reference in references:
        key = (reference.reference_type, reference.reference_id, reference.version)
        if key in seen:
            continue
        seen.add(key)
        if (
            not reference.eligible
            or reference.available_at is None
            or _as_utc(reference.available_at) > normalized_cutoff
        ):
            excluded.append(reference)
            continue
        included[routing[reference.reference_type]].append(reference)
    raw = {
        "instrument": requirement.instrument_code,
        "objective": requirement.research_objective,
        "cutoff": normalized_cutoff.isoformat(),
        "refs": sorted(["|".join(key) for key in seen]),
    }
    version = "p7-intel-" + hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()[:16]
    missing = []
    if not included["facts"]:
        missing.append("缺少在数据截止时间前可用且具备资格的事实数据")
    return StrategyIntelligencePackage(
        instrument_code=requirement.instrument_code,
        asset_scope=requirement.asset_scope,
        research_objective=requirement.research_objective,
        data_cutoff=normalized_cutoff,
        excluded_references=excluded,
        missing_information=missing,
        limitations=["当前生成的策略假设用于历史回放，不代表过去真实发出过交易信号"],
        token_budget=token_budget,
        package_version=version,
        **included,
    )


def content_hash(requirement: StrategyRequirement, package_version: str, code: str) -> str:
    payload = {"requirement": requirement.model_dump(mode="json"), "package": package_version, "code": code}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def assess_backtest(
    capability: StrategyInstrumentCapability,
    execution_class: ExecutionClass,
    evidence: BacktestEvidence,
) -> BacktestAssessment:
    reasons: list[str] = []
    blocking_reasons: list[str] = []
    limitations: list[str] = list(capability.limitations)
    if evidence.instrument_code != capability.instrument_code:
        return BacktestAssessment(technical_status="rejected", research_quality="insufficient_evidence", performance_state="not_assessable", reproducible=False, formal_result=False, reasons=["结果标的与冻结策略版本不一致"], limitations=limitations)
    complete_models = all((evidence.cost_model_version, evidence.fill_model_version, evidence.settlement_model_version, evidence.accounting_model_version))
    complete_accounting = bool(
        evidence.initial_capital
        and evidence.capital_currency
        and evidence.equity_curve
        and evidence.raw_log_reference
    )
    reproducible = bool(
        evidence.data_snapshot_version
        and complete_models
        and complete_accounting
        and evidence.external_service_version
        and evidence.external_task_id
    )
    if evidence.trade_count == 0:
        reasons.append(f"零成交：{evidence.zero_trade_reason.value}")
        if evidence.zero_trade_reason != ZeroTradeReason.NO_SIGNAL:
            blocking_reasons.append(reasons[-1])
    if not complete_models:
        blocking_reasons.append("成本、成交、结算或核算模型版本不完整")
    if not complete_accounting:
        blocking_reasons.append("初始资金、计价币种、净值序列或执行日志不完整")
    if not evidence.external_service_version or not evidence.external_task_id:
        blocking_reasons.append("缺少可追溯的外部服务版本或任务编号")
    if evidence.trade_count > 0 and not evidence.daily_settlements:
        blocking_reasons.append("存在成交但没有结算记录")
    if evidence.order_count > 0 and len(evidence.orders) != evidence.order_count:
        blocking_reasons.append("委托数量与委托明细不一致")
    reasons.extend(blocking_reasons)
    formal = (
        execution_class == ExecutionClass.FORMAL
        and capability.formal_backtest_enabled
        and reproducible
        and not blocking_reasons
    )
    quality = "formal" if formal else "experimental" if execution_class != ExecutionClass.FORMAL else "insufficient_evidence"
    pnl = evidence.realized_pnl
    performance = "not_assessable" if pnl is None else "profitable" if pnl > 0 else "loss_making" if pnl < 0 else "flat"
    technical_status = "succeeded"
    if evidence.zero_trade_reason in {
        ZeroTradeReason.CODE_FAILURE,
        ZeroTradeReason.EXTERNAL_ERROR,
        ZeroTradeReason.UNVERIFIABLE_RESULT,
    }:
        technical_status = "failed"
    elif evidence.zero_trade_reason in {
        ZeroTradeReason.INSTRUMENT_CAPABILITY,
        ZeroTradeReason.DATA_INSUFFICIENT,
    }:
        technical_status = "rejected"
    return BacktestAssessment(
        technical_status=technical_status,
        research_quality=quality,
        performance_state=performance,
        reproducible=reproducible,
        formal_result=formal,
        reasons=reasons or ["技术执行完成；投资表现与研究质量独立评价"],
        limitations=limitations,
    )
