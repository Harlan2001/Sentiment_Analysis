"""核验策略标的能力、研究信息的可见时点及回测结果资格。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Iterable

from backend.common.datetime_util import as_utc
from backend.strategy.p7_contracts import (
    BacktestAssessment,
    BacktestEvidence,
    CapabilityState,
    ExecutionClass,
    IntelligenceReference,
    StrategyInstrumentCapability,
    StrategyIntelligencePackage,
    StrategyRequirement,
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
    """将标的支持状态转换为能力说明，列出无法执行正式研究回测的具体原因。"""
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
        _capability(
            "FCT_T_MAIN",
            "中金所10年期国债期货连续研究序列",
            "china_government_bond_futures",
            "continuous_series",
            CapabilityState.BASIC_VALIDATED,
            market="CFFEX",
            currency="CNY",
            legacy=True,
            limitations=[
                "存在非零成交历史记录，但缺少逐时点具体合约映射、换月、成本、保证金和逐日结算的完整独立证据"
            ],
        ),
        _capability(
            "100040",
            "FCT_T_MAIN兼容别名",
            "china_government_bond_futures",
            "continuous_series",
            CapabilityState.CONFIGURED,
            market="CFFEX",
            currency="CNY",
            legacy=True,
            alias_of="FCT_T_MAIN",
            limitations=["仅为兼容别名，不继承FCT_T_MAIN的基础验证证据"],
        ),
        _capability(
            "FCT_TS_MAIN",
            "中金所2年期国债期货连续研究序列",
            "china_government_bond_futures",
            "continuous_series",
            CapabilityState.CONFIGURED,
            market="CFFEX",
            currency="CNY",
            legacy=True,
            limitations=["连续序列不能直接成交，缺少具体合约与换月证据"],
        ),
        _capability(
            "FCT_TL_MAIN",
            "中金所30年期国债期货连续研究序列",
            "china_government_bond_futures",
            "continuous_series",
            CapabilityState.CONFIGURED,
            market="CFFEX",
            currency="CNY",
            legacy=True,
            limitations=["连续序列不能直接成交，缺少具体合约与换月证据"],
        ),
        _capability(
            "IBK_G10Y_ACTV",
            "银行间10Y国债活跃券别名",
            "china_government_bond",
            "active_bond_alias",
            CapabilityState.CONFIGURED,
            market="CIBM",
            currency="CNY",
            legacy=True,
            limitations=["活跃券别名不是版本固定的具体债券，缺少完整成交、成本和现金流核算证据"],
        ),
        _capability(
            "IBK_CDB10_ACTV",
            "银行间10Y国开活跃券别名",
            "china_government_bond",
            "active_bond_alias",
            CapabilityState.CONFIGURED,
            market="CIBM",
            currency="CNY",
            legacy=True,
            limitations=["活跃券别名不是版本固定的具体债券，缺少完整成交、成本和现金流核算证据"],
        ),
        _capability(
            "CREDIT_CURVE_10Y",
            "10Y整体信用曲线",
            "credit_bond",
            "research_indicator",
            CapabilityState.NOT_ENABLED,
            market="CIBM",
            currency="CNY",
            limitations=["整体收益率或利差曲线是研究指标，不是可交易债券"],
        ),
        _capability(
            "UST_2Y",
            "美债2Y收益率期限点",
            "us_treasury",
            "research_indicator",
            CapabilityState.NOT_ENABLED,
            market="UST",
            currency="USD",
            limitations=["收益率期限点不是具体债券或获准交易工具"],
        ),
        _capability(
            "UST_10Y",
            "美债10Y收益率期限点",
            "us_treasury",
            "research_indicator",
            CapabilityState.NOT_ENABLED,
            market="UST",
            currency="USD",
            limitations=["收益率期限点不是具体债券或获准交易工具"],
        ),
        _capability(
            "UST_30Y",
            "美债30Y收益率期限点",
            "us_treasury",
            "research_indicator",
            CapabilityState.NOT_ENABLED,
            market="UST",
            currency="USD",
            limitations=["收益率期限点不是具体债券或获准交易工具"],
        ),
    )
}


def list_capabilities() -> list[StrategyInstrumentCapability]:
    return [item.model_copy(deep=True) for item in _CAPABILITIES.values()]


def get_capability(code: str) -> StrategyInstrumentCapability:
    """规范化标的代码，返回独立的能力副本。未登记的标的保留不可用状态。"""
    normalized = code.strip().upper()
    if normalized not in _CAPABILITIES:
        return _capability(
            normalized,
            normalized,
            "china_government_bond",
            "research_indicator",
            CapabilityState.NOT_ENABLED,
            market="UNKNOWN",
            currency="CNY",
            limitations=["标的尚未登记，不能静默替换为其他标的"],
        )
    return _CAPABILITIES[normalized].model_copy(deep=True)


def preflight(code: str, execution_class: ExecutionClass) -> dict[str, object]:
    """按请求的执行类别分别核对标的能力，返回允许范围和阻止执行的原因。"""
    capability = get_capability(code)
    allowed = capability.research_enabled
    reasons: list[str] = []
    if execution_class == ExecutionClass.FORMAL:
        allowed = (
            capability.formal_backtest_enabled
            and capability.state == CapabilityState.FORMAL_RESEARCH_BACKTEST
        )
        reasons = [] if allowed else list(capability.rejection_reasons)
    elif execution_class == ExecutionClass.EXPERIMENTAL:
        allowed = capability.legacy_generation_enabled or capability.state in {
            CapabilityState.BASIC_VALIDATED,
            CapabilityState.CONFIGURED,
        }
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
    """检查能力升级是否逐级进行，防止别名继承未经验证的正式回测资格。"""
    current = get_capability(candidate.instrument_code)
    order = list(CapabilityState)
    errors: list[str] = []
    if order.index(candidate.state) > order.index(current.state) + 1:
        errors.append("能力状态不能跳级")
    if candidate.alias_of and candidate.state == CapabilityState.FORMAL_RESEARCH_BACKTEST:
        errors.append("别名不能借用被指向标的的证据升级正式能力")
    if (
        candidate.state == CapabilityState.FORMAL_RESEARCH_BACKTEST
        and not candidate.formal_backtest_enabled
    ):
        errors.append("正式状态必须显式开启 formal_backtest_enabled")
    if candidate.state == CapabilityState.FORMAL_RESEARCH_BACKTEST:
        errors.append("正式能力升级需要独立核验凭据，不能通过客户端 passed 声明授予")
        if any(
            item.usage == "development_test" or "fixture" in item.source.lower()
            for item in candidate.evidence
        ):
            errors.append("development_test 证据不能升级正式能力")
    return errors


def build_intelligence_package(
    requirement: StrategyRequirement,
    references: Iterable[IntelligenceReference],
    *,
    data_cutoff: datetime,
    token_budget: int = 6000,
) -> StrategyIntelligencePackage:
    """去重并核对引用的可见时间，将同一截止时点的来源整理为可复现的策略情报包。"""
    included: dict[str, list[IntelligenceReference]] = {
        "facts": [],
        "research_judgments": [],
        "historical_statistics": [],
        "forecasts": [],
        "portfolio_constraints": [],
        "user_assumptions": [],
    }
    excluded: list[IntelligenceReference] = []
    routing = {
        "market_data": "facts",
        "event_evidence": "facts",
        "factor_application": "research_judgments",
        "historical_research": "historical_statistics",
        "qualified_forecast": "forecasts",
        "portfolio_risk": "portfolio_constraints",
        "user_assumption": "user_assumptions",
    }
    seen: set[tuple[str, str, str]] = set()
    normalized_cutoff = as_utc(data_cutoff)
    for reference in references:
        key = (reference.reference_type, reference.reference_id, reference.version)
        if key in seen:
            continue
        seen.add(key)
        if (
            not reference.eligible
            or (reference.usage == "development_test" and requirement.usage != "development_test")
            or reference.available_at is None
            or as_utc(reference.available_at) > normalized_cutoff
        ):
            excluded.append(reference)
            continue
        included[routing[reference.reference_type]].append(reference)
    raw = {
        "requirement": requirement.model_dump(mode="json"),
        "cutoff": normalized_cutoff.isoformat(),
        "included": {
            key: [
                r.model_dump(mode="json")
                for r in sorted(value, key=lambda r: (r.reference_type, r.reference_id, r.version))
            ]
            for key, value in included.items()
        },
        "excluded": [
            r.model_dump(mode="json")
            for r in sorted(excluded, key=lambda r: (r.reference_type, r.reference_id, r.version))
        ],
        "token_budget": token_budget,
    }
    version = (
        "p7-intel-" + hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()[:16]
    )
    missing = []
    if not included["facts"]:
        missing.append("缺少在数据截止时间前可用且具备资格的事实数据")
    return StrategyIntelligencePackage(
        usage=requirement.usage,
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
    """对排序后的结构化输入计算内容摘要，消除字典字段顺序的影响。"""
    payload = {
        "requirement": requirement.model_dump(mode="json"),
        "package": package_version,
        "code": code,
    }
    return hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def assess_backtest(
    capability: StrategyInstrumentCapability,
    execution_class: ExecutionClass,
    evidence: BacktestEvidence,
) -> BacktestAssessment:
    from backend.strategy.p7_evidence import assess_execution

    return assess_execution(capability, execution_class, evidence)
