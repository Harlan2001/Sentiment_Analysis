"""定义市场观测、来源和时间字段，根据可用性与质量计算展示状态。"""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field

QualityStatus = Literal["fresh", "stale", "partial", "missing", "error"]
PerformanceStatus = Literal["available", "insufficient_data", "not_applicable", "error"]


class MarketQuality(BaseModel):
    status: QualityStatus
    latest_observation: str | None = None
    warnings: list[str] = Field(default_factory=list)
    stale_after_days: int | None = None


class MarketObservation(BaseModel):
    observed_at: str
    value: float | None
    unit: str
    components: dict[str, Any] = Field(default_factory=dict)


class MarketInstrument(BaseModel):
    instrument_id: str
    label: str
    selector: str
    metric: str
    unit: str
    latest: MarketObservation | None = None
    previous: MarketObservation | None = None
    change_value: float | None = None
    change_unit: str | None = None
    series: list[MarketObservation] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)


class MarketSnapshot(BaseModel):
    asset_scope: str
    display_name: str
    default_instrument: str
    source: dict[str, str]
    observed_at: str | None = None
    published_at: str | None = None
    available_at: str | None = None
    ingested_at: str | None = None
    timezone: str
    calendar: str
    quality: MarketQuality
    instruments: list[MarketInstrument] = Field(default_factory=list)
    details: dict[str, Any] = Field(default_factory=dict)


class MarketOverview(BaseModel):
    assets: dict[str, MarketSnapshot]
    generated_at: str


class MarketPerformance(BaseModel):
    """P4 统一市场表现结果。

    ``change_value`` 始终是 ``target_metric`` 本身的变化，不等同于价格收益或
    策略盈亏。不同资产可共用结果外壳，但不因此获得可横向排名的同一量纲。
    """

    asset_scope: str
    instrument_id: str
    target_metric: str
    start_value: float | None = None
    end_value: float | None = None
    change_value: float | None = None
    unit: str
    start_at: str | None = None
    end_at: str | None = None
    horizon: str
    calculation_method: str
    benchmark_id: str | None = None
    source_references: list[str] = Field(default_factory=list)
    data_snapshot_id: str
    quality_status: PerformanceStatus
    calculator_version: str = "p4-market-performance-v1"
    components: dict[str, Any] = Field(default_factory=dict)
    limitations: list[str] = Field(default_factory=list)


def display_quality(
    latest_observation: str | None,
    *,
    partial_warnings: list[str] | None = None,
    stale_after_days: int = 7,
) -> MarketQuality:
    """根据最新观测、来源更新周期和局部缺口判断展示状态，保留质量告警。"""
    warnings = list(partial_warnings or [])
    if not latest_observation:
        return MarketQuality(status="missing", warnings=warnings or ["暂无可用市场观测"])
    try:
        age = (date.today() - date.fromisoformat(latest_observation[:10])).days
    except ValueError:
        return MarketQuality(status="partial", latest_observation=latest_observation, warnings=warnings + ["数据日期格式异常"])
    if age > stale_after_days:
        warnings.append(f"最新观测距今 {age} 个自然日；{stale_after_days} 日为展示级新鲜度提示，非数据源 SLA")
        return MarketQuality(status="stale", latest_observation=latest_observation, warnings=warnings, stale_after_days=stale_after_days)
    return MarketQuality(
        status="partial" if warnings else "fresh",
        latest_observation=latest_observation,
        warnings=warnings,
        stale_after_days=stale_after_days,
    )
