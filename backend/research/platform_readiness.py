"""平台能力与运行状态。研究入口默认开放，预测、风险与回测资格独立核验。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from time import perf_counter
from typing import Callable

from backend.common.database import get_repo_connection
from backend.research.forecast.registry import ForecastCapabilityRegistry
from backend.research.profiles import ASSET_PROFILES, get_asset_profile
from backend.strategy.p7_service import list_capabilities as list_strategy_capabilities

RESEARCH_FEATURES = frozenset(
    {
        "market_data",
        "event_research",
        "factor_research",
        "forecast_research",
        "portfolio_research",
        "strategy_research",
    }
)


class FeatureDisabledError(RuntimeError):
    """请求的研究能力或资产未登记，当前无法使用。"""


@dataclass(frozen=True)
class FeatureDecision:
    feature: str
    asset_scope: str | None
    allowed: bool
    business_status: str
    reasons: list[str]
    operational_only: bool = True


def feature_decision(feature: str, asset_scope: str | None = None) -> FeatureDecision:
    """检查能力是否登记并解析资产别名，返回可用状态和无法识别的具体原因。"""
    if feature not in RESEARCH_FEATURES and feature not in {
        "external_llm",
        "dream_strategy_execution",
    }:
        return FeatureDecision(feature, asset_scope, False, "unknown_feature", ["未登记的平台能力"])
    canonical: str | None = None
    if asset_scope is not None:
        try:
            canonical = get_asset_profile(asset_scope).asset_scope
        except ValueError:
            return FeatureDecision(
                feature, asset_scope, False, "unknown_asset", [f"未登记的资产: {asset_scope}"]
            )
    return FeatureDecision(
        feature=feature,
        asset_scope=canonical,
        allowed=True,
        business_status="available",
        reasons=[],
    )


def require_feature(feature: str, asset_scope: str | None = None) -> None:
    decision = feature_decision(feature, asset_scope)
    if not decision.allowed:
        raise FeatureDisabledError("；".join(decision.reasons))


def capability_matrix() -> dict[str, object]:
    """按资产汇总行情、预测和策略能力，分开统计已登记目标与满足正式条件的目标。"""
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
            item
            for item in strategy_capabilities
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
                    "engineering_only": sum(
                        item.capability_status == "engineering_only" for item in forecasts
                    ),
                    "legacy_compatible": sum(
                        item.capability_status == "legacy_compatible" for item in forecasts
                    ),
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
        "gate_invariant": "研究功能默认开放，预测、风险与回测资格独立核验",
    }


def _probe_database() -> dict[str, object]:
    """测量数据库响应时间，发生异常时仅返回异常类型，避免暴露连接信息。"""
    started = perf_counter()
    try:
        with get_repo_connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return {
            "status": "ready",
            "latency_ms": round((perf_counter() - started) * 1000, 2),
        }
    except Exception as exc:  # 可用性检查应报告故障，工作台其他功能仍可继续使用。
        return {
            "status": "unavailable",
            "latency_ms": round((perf_counter() - started) * 1000, 2),
            "error_type": type(exc).__name__,
        }


def readiness_report(
    database_probe: Callable[[], dict[str, object]] = _probe_database,
) -> dict[str, object]:
    """汇总数据库探测结果和平台能力。模型与策略入口可用不代表外部调用已经成功。"""
    matrix = capability_matrix()
    database = database_probe()
    llm = feature_decision("external_llm")
    dream = feature_decision("dream_strategy_execution")
    formal_count = matrix["summary"]["formal_backtest_instruments"]  # type: ignore[index]
    blockers = []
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
