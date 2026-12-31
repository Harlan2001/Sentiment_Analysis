"""登记四类资产的预测目标、期限以及可用能力。"""

from __future__ import annotations

from backend.market_data.contracts import MATRIX
from backend.research.forecast.contracts import ForecastTarget

REGISTRY_VERSION = "p5-matrix-v2"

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
    """根据资产、标的、指标、期限和预测类型生成唯一目标，并登记标签口径与使用条件。"""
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
        required_data=[
            "target_market_series",
            "historical_available_at",
            "versioned_feature_snapshot",
        ],
        capability_status=status,
        capability_reason=reason,
        blockers=blockers,
        legacy_compatible=legacy,
    )


def _build_targets() -> tuple[ForecastTarget, ...]:
    """展开四类资产的支持矩阵，按期限和预测类型登记能力及尚未满足的条件。"""
    targets = []
    for asset, instruments in MATRIX.items():
        metric = (
            "credit_spread"
            if asset == "credit_bond"
            else "futures_price"
            if asset == "cn_treasury_futures"
            else "yield"
        )
        for instrument in instruments:
            for horizon in HORIZONS:
                for kind in FORECAST_TYPES:
                    numeric = kind in {"probability", "magnitude", "interval"}
                    target = _target(
                        asset,
                        instrument,
                        metric,
                        "percent" if metric == "futures_price" else "bp",
                        horizon,
                        calendar="US_BOND"
                        if asset == "us_treasury"
                        else "CFFEX"
                        if asset == "cn_treasury_futures"
                        else "CN_BOND",
                        status="blocked" if numeric else "engineering_only",
                        reason="独立校准未通过，数值输出关闭"
                        if numeric
                        else "须核验P4、时点数据和purge/embargo后的独立事件样本",
                        blockers=["独立校准与留出评价凭证"]
                        if numeric
                        else [
                            "P4资格",
                            "历史可用时间及行情质量",
                            "足够独立事件样本",
                            "purge/embargo时间切分",
                        ],
                        forecast_type=kind,
                    )
                    target.registry_version = REGISTRY_VERSION
                    target.label_definition = f"从预测时已可获得基线至当地独立日历第 {HORIZONS[horizon]} 个后续交易日的{metric}变化；缺报价不顺延"
                    targets.append(target)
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
