"""P8 platform readiness, runtime bypasses and truthful capability aggregation.

Runtime flags are operational kill switches only.  They can make an existing
capability unavailable, but must never promote a P5/P6/P7 business gate.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass
from time import perf_counter
from typing import Callable

from backend.common.database import get_repo_connection
from backend.config.config import API_PREFIX
from backend.research.forecast.registry import ForecastCapabilityRegistry
from backend.research.profiles import ASSET_PROFILES, get_asset_profile
from backend.strategy.p7_service import list_capabilities as list_strategy_capabilities


def _env_enabled(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


FEATURE_FLAGS = {
    "market_data": ("P8_FEATURE_MARKET_DATA_ENABLED", True),
    "event_research": ("P8_FEATURE_EVENT_RESEARCH_ENABLED", True),
    "factor_research": ("P8_FEATURE_FACTOR_RESEARCH_ENABLED", True),
    "forecast_research": ("P8_FEATURE_FORECAST_RESEARCH_ENABLED", True),
    "portfolio_research": ("P8_FEATURE_PORTFOLIO_RESEARCH_ENABLED", True),
    "strategy_research": ("P8_FEATURE_STRATEGY_RESEARCH_ENABLED", True),
    # External capabilities stay disabled until their independent approvals exist.
    "external_llm": ("P8_EXTERNAL_LLM_APPROVED", False),
    "dream_strategy_execution": ("P8_DREAM_STRATEGY_APPROVED", False),
}

ASSET_FLAGS = {
    "cn_gov_bond": ("P8_ASSET_CGB_ENABLED", True),
    "credit_bond": ("P8_ASSET_CREDIT_ENABLED", True),
    "cn_treasury_futures": ("P8_ASSET_FUTURES_ENABLED", True),
    "us_treasury": ("P8_ASSET_UST_ENABLED", True),
}

ROUTE_FEATURE_PREFIXES = (
    ("/sapi/research/market-data", "market_data"),
    ("/sapi/research-events", "event_research"),
    ("/sapi/research-factors", "factor_research"),
    ("/sapi/forecast", "forecast_research"),
    ("/sapi/research/portfolios", "portfolio_research"),
    ("/sapi/research/strategies", "strategy_research"),
)


class FeatureDisabledError(RuntimeError):
    """Raised when an operational kill switch isolates a feature or asset."""


@dataclass(frozen=True)
class FeatureDecision:
    feature: str
    asset_scope: str | None
    allowed: bool
    business_status: str
    reasons: list[str]
    operational_only: bool = True


def feature_decision(feature: str, asset_scope: str | None = None) -> FeatureDecision:
    if feature not in FEATURE_FLAGS:
        return FeatureDecision(feature, asset_scope, False, "unknown_feature", ["未登记的平台能力"])
    reasons: list[str] = []
    env_name, default = FEATURE_FLAGS[feature]
    if not _env_enabled(env_name, default):
        reasons.append(f"运行时旁路已关闭 {feature}")
    if feature == "dream_strategy_execution" and not os.getenv("P7_PAID_EXECUTION_APPROVAL_REFERENCE", "").strip():
        reasons.append("付费策略服务缺少独立批准记录")
    canonical: str | None = None
    if asset_scope:
        try:
            canonical = get_asset_profile(asset_scope).asset_scope
        except ValueError:
            return FeatureDecision(feature, asset_scope, False, "unknown_asset", [f"未登记的资产: {asset_scope}"])
        asset_env, asset_default = ASSET_FLAGS[canonical]
        if not _env_enabled(asset_env, asset_default):
            reasons.append(f"{ASSET_PROFILES[canonical].display_name}已被运行时隔离")
    return FeatureDecision(
        feature=feature,
        asset_scope=canonical,
        allowed=not reasons,
        business_status="available" if not reasons else "operationally_disabled",
        reasons=reasons,
    )


def require_feature(feature: str, asset_scope: str | None = None) -> None:
    decision = feature_decision(feature, asset_scope)
    if not decision.allowed:
        raise FeatureDisabledError("；".join(decision.reasons))


def route_feature(path: str) -> str | None:
    """Map only P8 research route families to operational kill switches."""
    return next(
        (feature for prefix, feature in ROUTE_FEATURE_PREFIXES if path == prefix or path.startswith(f"{prefix}/")),
        None,
    )


def operational_rejection(path: str, decision: FeatureDecision) -> dict[str, str]:
    """B04用户入口隐藏运行开关诊断；旧接口保留原响应。"""
    if path == f"{API_PREFIX}/research/market-data/coverage":
        return {"detail": "行情功能暂不可用，请联系管理员确认开放安排"}
    return {"detail": "；".join(decision.reasons), "business_status": decision.business_status}


def capability_matrix() -> dict[str, object]:
    forecast_targets = ForecastCapabilityRegistry().list()
    strategy_capabilities = list_strategy_capabilities()
    formal_targets = [item for item in forecast_targets if item.capability_status == "formal"]
    formal_backtests = [item for item in strategy_capabilities if item.formal_backtest_enabled]
    assets = []
    strategy_asset_aliases = {
        "china_government_bond": "cn_gov_bond",
        "china_government_bond_futures": "cn_treasury_futures",
    }
    for scope, profile in ASSET_PROFILES.items():
        forecasts = [item for item in forecast_targets if item.asset_scope == scope]
        strategies = [
            item for item in strategy_capabilities
            if strategy_asset_aliases.get(item.asset_scope, item.asset_scope) == scope
        ]
        assets.append(
            {
                "asset_scope": scope,
                "short_code": profile.short_code,
                "display_name": profile.display_name,
                "runtime": asdict(feature_decision("market_data", scope)),
                "market_capabilities": profile.capabilities,
                "forecast": {
                    "registered": len(forecasts),
                    "formal": sum(item.capability_status == "formal" for item in forecasts),
                    "engineering_only": sum(item.capability_status == "engineering_only" for item in forecasts),
                    "legacy_compatible": sum(item.capability_status == "legacy_compatible" for item in forecasts),
                    "blocked": sum(item.capability_status == "blocked" for item in forecasts),
                },
                "strategy": {
                    "registered": len(strategies),
                    "formal_backtest": sum(item.formal_backtest_enabled for item in strategies),
                },
            }
        )
    return {
        "stage": "P8",
        "acceptance_state": "engineering_in_progress",
        "assets": assets,
        "summary": {
            "forecast_targets_registered": len(forecast_targets),
            "formal_forecast_targets": len(formal_targets),
            "strategy_instruments_registered": len(strategy_capabilities),
            "formal_backtest_instruments": len(formal_backtests),
        },
        "gate_invariant": "运行时开关只允许降级或隔离，不得覆盖P5/P6/P7业务门禁",
    }


def _probe_database() -> dict[str, object]:
    started = perf_counter()
    try:
        with get_repo_connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return {
            "status": "ready",
            "latency_ms": round((perf_counter() - started) * 1000, 2),
        }
    except Exception as exc:  # readiness must report, not crash the whole workspace
        return {
            "status": "unavailable",
            "latency_ms": round((perf_counter() - started) * 1000, 2),
            "error_type": type(exc).__name__,
        }


def readiness_report(
    database_probe: Callable[[], dict[str, object]] = _probe_database,
) -> dict[str, object]:
    matrix = capability_matrix()
    database = database_probe()
    llm = feature_decision("external_llm")
    dream = feature_decision("dream_strategy_execution")
    formal_count = matrix["summary"]["formal_backtest_instruments"]  # type: ignore[index]
    blockers = []
    if not llm.allowed:
        blockers.append("LLM审批未完成：仅可使用确定性研究链路")
    if not dream.allowed:
        blockers.append("DreamStrategy正式授权未完成：禁止真实外部执行")
    if formal_count == 0:
        blockers.append("正式回测标的为0：不得宣称策略正式回测或生产准入")
    if database["status"] != "ready":
        blockers.append("数据库不可用：数据依赖页面降级，平台存活状态不受影响")
    return {
        "liveness": "ok",
        "readiness": "ready" if database["status"] == "ready" else "degraded",
        "stage": "P8",
        "acceptance_state": "conditional_engineering_only",
        "database": database,
        "deterministic_research": {"status": "available"},
        "external_llm": asdict(llm),
        "dream_strategy_execution": asdict(dream),
        "formal_backtest_instruments": formal_count,
        "blockers": blockers,
        "external_probe_performed": False,
    }
