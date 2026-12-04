"""P5 四资产预测目标和能力登记。"""

from __future__ import annotations

from backend.research.forecast.contracts import ForecastTarget

HORIZONS = {"1D": 1, "5D": 5, "20D": 20}
FORECAST_TYPES = ("direction", "qualitative", "probability", "magnitude", "interval")
EVALUATION_METHODS = {
    "qualitative": ["coverage_rate", "refusal_rate"],
    "direction": ["direction_accuracy", "majority_direction_baseline", "coverage_rate"],
    "probability": ["brier_score", "calibration", "coverage_rate"],
    "magnitude": ["mae", "rmse", "coverage_rate"],
    "interval": ["interval_coverage", "interval_width", "coverage_rate"],
}


def _target(
    asset_scope: str,
    instrument_id: str,
    target_metric: str,
    unit: str,
    horizon: str,
    *,
    calendar: str,
    status: str,
    reason: str,
    blockers: list[str],
    legacy: bool = False,
    forecast_type: str = "direction",
) -> ForecastTarget:
    target_key = f"{asset_scope}:{instrument_id}:{target_metric}:{horizon}:{forecast_type}"
    label_definitions = {
        "qualitative": "基于截止时点合格证据形成带假设、反向风险和失效条件的定性研究，不生成数值标签",
        "direction": f"从预测截止时点后的当前有效观测到第 {HORIZONS[horizon]} 个有效观测的{target_metric}真实变化方向",
        "probability": f"第 {HORIZONS[horizon]} 个有效观测的{target_metric}方向事件及经校准概率",
        "magnitude": f"第 {HORIZONS[horizon]} 个有效观测相对起点的{target_metric}真实变化幅度",
        "interval": f"第 {HORIZONS[horizon]} 个有效观测的{target_metric}真实值或变化落入预测区间",
    }
    return ForecastTarget(
        target_key=target_key,
        asset_scope=asset_scope,
        instrument_id=instrument_id,
        target_metric=target_metric,
        unit=unit,
        horizon=horizon,
        observation_count=HORIZONS[horizon],
        forecast_type=forecast_type,
        calendar_id=calendar,
        label_definition=label_definitions[forecast_type],
        evaluation_methods=EVALUATION_METHODS[forecast_type],
        required_data=["target_market_series", "historical_available_at", "versioned_feature_snapshot"],
        capability_status=status,
        capability_reason=reason,
        blockers=blockers,
        legacy_compatible=legacy,
    )


def _build_targets() -> tuple[ForecastTarget, ...]:
    targets: list[ForecastTarget] = []
    for horizon in HORIZONS:
        for forecast_type in FORECAST_TYPES:
            legacy_type = forecast_type in {"direction", "qualitative", "probability", "magnitude"}
            targets.append(
                _target(
                    "cn_gov_bond",
                    "CN_GB_10Y",
                    "yield",
                    "percent",
                    horizon,
                    calendar="CN_BOND",
                    status="legacy_compatible" if legacy_type else "blocked",
                    reason=(
                        "保留现有中国10Y国债报告；旧概率、幅度与置信度尚未按P5标准校准"
                        if legacy_type
                        else "现有中国国债报告没有经过验证的正式预测区间"
                    ),
                    blockers=["旧报告不是P5正式训练模型", "历史available_at覆盖不足"],
                    legacy=legacy_type,
                    forecast_type=forecast_type,
                )
            )
            credit_open = forecast_type in {"direction", "qualitative"}
            targets.append(
                _target(
                    "credit_bond",
                    "CREDIT_CURVE_ALL_10Y",
                    "credit_yield",
                    "percent",
                    horizon,
                    calendar="CN_BOND",
                    status="engineering_only" if credit_open else "blocked",
                    reason=(
                        "可验证整体信用曲线的数据与测试流水线，但尚不具备正式训练资格"
                        if credit_open
                        else "概率、幅度或区间尚无独立校准和评价证据"
                    ),
                    blockers=["历史available_at缺失", "正式样本门槛未确认", "信用分层数据不足"],
                    forecast_type=forecast_type,
                )
            )
            futures_open = forecast_type == "qualitative"
            targets.append(
                _target(
                    "cn_treasury_futures",
                    "FUT_T",
                    "futures_price",
                    "price_point",
                    horizon,
                    calendar="CFFEX",
                    status="engineering_only" if futures_open else "blocked",
                    reason=(
                        "现有会员持仓可支持带限制的定性研究，但不能生成价格方向或数值预测"
                        if futures_open
                        else "当前只有会员持仓结构，不能替代具体合约价格预测标签"
                    ),
                    blockers=["缺少合格OHLC/结算价历史", "缺少合约映射与换月版本"],
                    forecast_type=forecast_type,
                )
            )
            for tenor in ("2Y", "10Y", "30Y"):
                ust_open = forecast_type in {"direction", "qualitative"}
                targets.append(
                    _target(
                        "us_treasury",
                        f"UST_{tenor}",
                        "yield",
                        "percent",
                        horizon,
                        calendar="US_BOND",
                        status="engineering_only" if ust_open else "blocked",
                        reason=(
                            f"{tenor}真实日频收益率可用于测试链路，正式训练仍受时间资格限制"
                            if ust_open
                            else f"{tenor}概率、幅度或区间尚无独立校准和评价证据"
                        ),
                        blockers=["历史available_at缺失", "美国交易日历最终规则待确认", "正式样本门槛未确认"],
                        forecast_type=forecast_type,
                    )
                )
    return tuple(targets)


TARGETS = _build_targets()


class ForecastCapabilityRegistry:
    """轻量静态登记；能力状态与客户金融结果分离。"""

    def __init__(self, targets: tuple[ForecastTarget, ...] = TARGETS) -> None:
        self._targets = {target.target_key: target for target in targets}

    def list(
        self,
        *,
        asset_scope: str | None = None,
        instrument_id: str | None = None,
    ) -> list[ForecastTarget]:
        return [
            target
            for target in self._targets.values()
            if (not asset_scope or target.asset_scope == asset_scope)
            and (not instrument_id or target.instrument_id == instrument_id)
        ]

    def resolve(self, target_key: str) -> ForecastTarget:
        try:
            return self._targets[target_key]
        except KeyError as exc:
            raise ValueError(f"未登记的预测目标: {target_key}") from exc
