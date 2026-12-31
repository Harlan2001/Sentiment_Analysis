"""定义监测范围、阈值、规则版本以及触发提醒所需的证据。"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, model_validator


class MonitoringCondition(StrEnum):
    THRESHOLD = "threshold"
    CHANGE = "change"
    EVENT = "event"


class ComparisonOperator(StrEnum):
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    EQ = "eq"


class MonitoringRuleSpec(BaseModel):
    asset_type: str | None = Field(default=None, max_length=32)
    instrument_id: str | None = Field(default=None, max_length=191)
    metric_key: str = Field(min_length=1, max_length=96)
    condition_type: MonitoringCondition
    operator: ComparisonOperator | None = None
    threshold_value: Decimal | None = None
    threshold_unit: str | None = Field(default=None, max_length=32)
    data_source: str = Field(min_length=1, max_length=191)
    source_frequency_seconds: int = Field(ge=60, le=31_536_000)
    check_frequency_seconds: int = Field(ge=60, le=31_536_000)
    maximum_data_age_seconds: int = Field(ge=60, le=31_536_000)
    user_timezone: str = Field(default="Asia/Shanghai", min_length=1, max_length=64)
    cooldown_seconds: int = Field(default=0, ge=0, le=31_536_000)
    enabled: bool = True

    @model_validator(mode="after")
    def validate_semantics(self) -> "MonitoringRuleSpec":
        """检查监测频率和可接受的数据年龄是否与来源更新周期相容。"""
        if self.check_frequency_seconds < self.source_frequency_seconds:
            raise ValueError("检查频率不得高于可靠数据来源频率")
        if self.maximum_data_age_seconds < self.source_frequency_seconds:
            raise ValueError("最大数据年龄不得短于来源更新周期")
        try:
            ZoneInfo(self.user_timezone)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("用户时区不是有效 IANA 时区") from exc
        if self.condition_type == MonitoringCondition.EVENT:
            if self.operator is not None or self.threshold_value is not None:
                raise ValueError("事件条件不得设置数值比较符或阈值")
        elif self.operator is None or self.threshold_value is None or not self.threshold_unit:
            raise ValueError("阈值和变化条件必须设置比较符、阈值及单位")
        return self


class MonitoringObservation(BaseModel):
    observed_value: Decimal | None = None
    previous_value: Decimal | None = None
    event_occurred: bool | None = None
    data_at: datetime
    acquired_at: datetime
    evaluated_at: datetime
    data_batch_id: str | None = Field(default=None, max_length=191)
    event_family_id: str | None = Field(default=None, max_length=191)
    source_record_id: str | None = Field(default=None, max_length=191)

    @model_validator(mode="after")
    def validate_times(self) -> "MonitoringObservation":
        timestamps = (self.data_at, self.acquired_at, self.evaluated_at)
        if any(value.tzinfo is None or value.utcoffset() is None for value in timestamps):
            raise ValueError("数据、获取及评价时间必须包含时区")
        if self.acquired_at < self.data_at:
            raise ValueError("获取时间不得早于数据所属时间")
        if self.evaluated_at < self.acquired_at:
            raise ValueError("评价时间不得早于获取时间")
        return self


class MonitoringDecision(BaseModel):
    matched: bool
    eligible: bool
    status: str
    comparison_value: Decimal | None = None
    observed_value: Decimal | None = None
    reason: str | None = None
    dedupe_key: str
    downstream_action: None = None
