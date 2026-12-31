"""按实际观测值计算不同资产的指标变化。

保留收益率和持仓的原始单位，避免将收益率变动或会员持仓变化解释为价格收益。"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Callable

from backend.research.market_contracts import MarketInstrument, MarketPerformance, MarketSnapshot

WINDOWS = {"1D": 1, "5D": 5, "20D": 20}


def _snapshot_id(snapshot: MarketSnapshot, instrument: MarketInstrument, horizon: str) -> str:
    """按快照、标的和研究周期生成稳定的来源编号，供同一版本结果复用。"""
    raw = json.dumps(
        {
            "asset_scope": snapshot.asset_scope,
            "instrument_id": instrument.instrument_id,
            "horizon": horizon,
            "source": snapshot.source.get("code", "unknown"),
            "series": [item.model_dump(mode="json") for item in instrument.series],
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"market:{hashlib.sha256(raw.encode()).hexdigest()[:20]}"


def _base(
    snapshot: MarketSnapshot,
    instrument: MarketInstrument,
    *,
    horizon: str,
    target_metric: str,
    unit: str,
    method: str,
    value: Callable[[Any], float | None],
    scale: float = 1.0,
    benchmark_id: str | None = None,
    components: dict[str, Any] | None = None,
    limitations: list[str] | None = None,
) -> MarketPerformance:
    """为同一周期的表现结果附加来源和指标口径，标记缺少计算所需观察值的情况。"""
    if horizon not in WINDOWS:
        raise ValueError(f"不支持的研究周期: {horizon}")
    window = WINDOWS[horizon]
    series = instrument.series
    common = dict(
        asset_scope=snapshot.asset_scope,
        instrument_id=instrument.instrument_id,
        target_metric=target_metric,
        unit=unit,
        horizon=horizon,
        calculation_method=method,
        benchmark_id=benchmark_id,
        source_references=[snapshot.source.get("code", "unknown"), snapshot.source.get("name", "unknown")],
        data_snapshot_id=_snapshot_id(snapshot, instrument, horizon),
        components=components or {},
        limitations=limitations or [],
    )
    if len(series) <= window:
        return MarketPerformance(**common, quality_status="insufficient_data")
    start, end = series[-window - 1], series[-1]
    start_value, end_value = value(start), value(end)
    if start_value is None or end_value is None:
        return MarketPerformance(
            **common,
            start_value=start_value,
            end_value=end_value,
            start_at=start.observed_at,
            end_at=end.observed_at,
            quality_status="insufficient_data",
        )
    return MarketPerformance(
        **common,
        start_value=round(start_value, 8),
        end_value=round(end_value, 8),
        change_value=round((end_value - start_value) * scale, 8),
        start_at=start.observed_at,
        end_at=end.observed_at,
        quality_status="available",
    )


def calculate_performance(
    snapshot: MarketSnapshot,
    instrument: MarketInstrument,
    horizon: str,
) -> list[MarketPerformance]:
    """按资产口径生成一个或多个可追溯结果。"""

    if snapshot.asset_scope == "cn_gov_bond":
        return [
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="yield_change",
                unit="bp",
                method="end_yield_minus_start_yield_times_100",
                value=lambda item: item.value,
                scale=100,
                benchmark_id=instrument.instrument_id,
                limitations=["收益率bp变化不是债券价格回报或总回报"],
            )
        ]

    if snapshot.asset_scope == "credit_bond":
        limitations = ["仅适用于整体信用曲线，不代表评级、行业、主体或单券"]
        return [
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="credit_yield_change",
                unit="bp",
                method="matched_credit_yield_end_minus_start_times_100",
                value=lambda item: _component(item, "credit_yield"),
                scale=100,
                limitations=limitations,
            ),
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="government_yield_change",
                unit="bp",
                method="same_tenor_same_date_government_yield_end_minus_start_times_100",
                value=lambda item: _component(item, "gov_yield"),
                scale=100,
                benchmark_id=f"CN_GB_{instrument.selector}",
                limitations=limitations,
            ),
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="credit_spread_change",
                unit="bp",
                method="same_tenor_same_date_credit_spread_end_minus_start",
                value=lambda item: item.value,
                benchmark_id=f"CN_GB_{instrument.selector}",
                limitations=limitations,
            ),
        ]

    if snapshot.asset_scope == "cn_treasury_futures":
        limitations = ["前20名会员持仓结构不是期货价格、持有收益、策略收益或PnL"]
        return [
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="member_long_short_ratio_change",
                unit="ratio",
                method="end_member_long_short_ratio_minus_start",
                value=lambda item: item.value,
                limitations=limitations,
            ),
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="top20_long_position_change",
                unit="contracts",
                method="end_top20_long_position_minus_start",
                value=lambda item: _component(item, "long_total"),
                limitations=limitations,
            ),
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="top20_short_position_change",
                unit="contracts",
                method="end_top20_short_position_minus_start",
                value=lambda item: _component(item, "short_total"),
                limitations=limitations,
            ),
        ]

    if snapshot.asset_scope == "us_treasury":
        limitations = ["日频收益率变化不是盘中反应、价格回报或总回报"]
        return [
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="us_yield_change",
                unit="bp",
                method="end_us_yield_minus_start_us_yield_times_100",
                value=lambda item: item.value,
                scale=100,
                benchmark_id=instrument.instrument_id,
                limitations=limitations,
            ),
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="cn_yield_change",
                unit="bp",
                method="same_date_cn_yield_end_minus_start_times_100",
                value=lambda item: _component(item, "cn_yield"),
                scale=100,
                benchmark_id=f"CN_GB_{instrument.selector}",
                limitations=limitations,
            ),
            _base(
                snapshot,
                instrument,
                horizon=horizon,
                target_metric="cn_us_spread_change",
                unit="bp",
                method="same_date_cn_minus_us_spread_end_minus_start",
                value=lambda item: _component(item, "cn_us_spread_bp"),
                benchmark_id=f"CN_GB_{instrument.selector}",
                limitations=[*limitations, "中美利差只使用双方同日有效观测，不插值"],
            ),
        ]

    raise ValueError(f"不支持的资产: {snapshot.asset_scope}")


def _component(observation: Any, key: str) -> float | None:
    value = observation.components.get(key)
    return float(value) if value is not None else None
