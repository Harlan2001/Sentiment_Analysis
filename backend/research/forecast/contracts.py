"""定义预测目标、样本、模型版本、预测结果和评价指标的数据格式。"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

AssetScope = Literal["cn_gov_bond", "credit_bond", "cn_treasury_futures", "us_treasury"]
ForecastHorizon = Literal["1D", "5D", "20D"]
ForecastType = Literal["qualitative", "direction", "probability", "magnitude", "interval"]
CapabilityStatus = Literal["legacy_compatible", "engineering_only", "blocked", "formal"]
DataQualification = Literal["formal", "exploratory", "development_test", "ineligible"]
ResultState = Literal[
    "normal",
    "degraded",
    "insufficient_evidence",
    "signal_conflict",
    "target_not_enabled",
    "system_failed",
    "expired",
    "insufficient_samples",
]
Direction = Literal["up", "down", "flat"]


class ForecastTarget(BaseModel):
    target_key: str
    asset_scope: AssetScope
    instrument_id: str
    target_metric: str
    unit: str
    horizon: ForecastHorizon
    observation_count: int = Field(ge=1)
    forecast_type: ForecastType
    calendar_id: str
    label_definition: str
    evaluation_methods: list[str]
    required_data: list[str]
    capability_status: CapabilityStatus
    capability_reason: str
    blockers: list[str] = Field(default_factory=list)
    legacy_compatible: bool = False
    registry_version: str = "p5-capability-v1"


class ForecastObservation(BaseModel):
    observed_at: datetime
    available_at: datetime | None = None
    value: float | None
    source: str
    source_version: str
    quality_status: str = "available"

    @model_validator(mode="after")
    def validate_times(self) -> "ForecastObservation":
        if self.observed_at.tzinfo is None:
            raise ValueError("observed_at 必须包含时区")
        if self.available_at is not None and self.available_at.tzinfo is None:
            raise ValueError("available_at 必须包含时区")
        return self


class FeatureValue(BaseModel):
    name: str
    value: float | None
    observed_at: datetime
    available_at: datetime | None
    source: str
    source_version: str
    quality_status: str
    missing_reason: str | None = None


class FeatureSnapshot(BaseModel):
    snapshot_id: str
    target_key: str
    as_of: datetime
    data_cutoff_at: datetime
    features: list[FeatureValue]
    calculation_version: str = "p5-basic-features-v1"
    limitations: list[str] = Field(default_factory=list)


class ForecastSample(BaseModel):
    sample_id: str
    target_key: str
    as_of: datetime
    data_cutoff_at: datetime
    label_realized_at: datetime | None = None
    label_direction: Direction | None = None
    label_change: float | None = None
    feature_snapshot: FeatureSnapshot | None = None
    qualification: DataQualification
    eligible: bool
    exclusion_reasons: list[str] = Field(default_factory=list)


class ForecastDataset(BaseModel):
    dataset_version: str
    target: ForecastTarget
    qualification: DataQualification
    builder_version: str
    samples: list[ForecastSample]
    created_at: datetime
    config: dict[str, Any]
    limitations: list[str] = Field(default_factory=list)

    @property
    def eligible_samples(self) -> list[ForecastSample]:
        return [sample for sample in self.samples if sample.eligible]


class TimeSplit(BaseModel):
    train: list[ForecastSample]
    validation: list[ForecastSample]
    test: list[ForecastSample]
    purged_sample_ids: list[str] = Field(default_factory=list)
    embargoed_sample_ids: list[str] = Field(default_factory=list)
    split_version: str = "p5-purged-time-split-v1"


class BaselineModelArtifact(BaseModel):
    model_version: str
    target_key: str
    dataset_version: str
    model_type: Literal["majority_direction"] = "majority_direction"
    predicted_direction: Direction
    class_counts: dict[str, int]
    environment: Literal["development_test", "formal"]
    status: Literal["test_only", "candidate", "formal"]
    trained_at: datetime
    config: dict[str, Any] = Field(default_factory=dict)


class PredictionRecord(BaseModel):
    sample_id: str
    result_state: ResultState
    actual_direction: Direction | None = None
    predicted_direction: Direction | None = None
    actual_change: float | None = None
    predicted_change: float | None = None
    probability_up: float | None = Field(default=None, ge=0, le=1)
    interval_lower: float | None = None
    interval_upper: float | None = None


class ForecastEvaluation(BaseModel):
    evaluation_version: str
    target_key: str
    model_version: str
    dataset_version: str
    total_target_count: int
    evaluated_count: int
    coverage_rate: float | None
    refusal_count: int
    direction_accuracy: float | None
    majority_baseline: float | None
    brier_score: float | None
    mae: float | None
    rmse: float | None
    interval_coverage: float | None
    metric_denominators: dict[str, int]
    limitations: list[str] = Field(default_factory=list)
    evaluated_at: datetime


class ForecastResult(BaseModel):
    forecast_version: str
    target: ForecastTarget
    result_state: ResultState
    generated_at: datetime
    data_cutoff_at: datetime
    forecast_start_at: datetime | None = None
    forecast_end_at: datetime | None = None
    target_direction: Direction | None = None
    probability: dict[str, float] | None = None
    expected_move: float | None = None
    prediction_interval: dict[str, float] | None = None
    model_confidence_level: Literal["high", "medium", "low"] | None = None
    evidence_quality: str
    calibration_state: str
    statistical_uncertainty: dict[str, Any] = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    invalidations: list[str] = Field(default_factory=list)
    reverse_risks: list[str] = Field(default_factory=list)
    reason: str | None = None
    recovery_conditions: list[str] = Field(default_factory=list)
    feature_snapshot_id: str | None = None
    dataset_version: str | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    environment: Literal["development_test", "formal", "legacy"]
    provenance: Literal["real_time", "back_simulated", "legacy_report"]

    @model_validator(mode="after")
    def enforce_optional_outputs(self) -> "ForecastResult":
        """按目标类型限制可返回的预测字段，拒绝或失败时不得附带方向或数值结论。"""
        refused = self.result_state in {
            "insufficient_evidence",
            "signal_conflict",
            "target_not_enabled",
            "system_failed",
            "insufficient_samples",
        }
        if refused and any(
            value is not None
            for value in (
                self.target_direction,
                self.probability,
                self.expected_move,
                self.prediction_interval,
            )
        ):
            raise ValueError("拒绝或失败状态不得填充预测方向、概率、幅度或区间")
        if self.target.forecast_type != "probability" and self.probability is not None:
            raise ValueError("非概率目标不得写入 probability")
        if self.target.forecast_type != "magnitude" and self.expected_move is not None:
            raise ValueError("非幅度目标不得写入 expected_move")
        if self.target.forecast_type != "interval" and self.prediction_interval is not None:
            raise ValueError("非区间目标不得写入 prediction_interval")
        return self
