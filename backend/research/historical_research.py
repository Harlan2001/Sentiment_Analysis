"""筛选有效历史样本，计算相关性和事件窗口统计量。"""

from __future__ import annotations

import math
import statistics
from collections import Counter
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class SampleCandidate(BaseModel):
    sample_id: str
    event_id: int
    event_family_id: str
    application_key: str
    fact_state: str
    available_at: datetime | None
    window_start: datetime | None
    window_end: datetime | None
    market_data_available: bool
    evidence_verified: bool
    generated_by_model: bool = False
    model_output_verified: bool = False
    interference_event_ids: list[int] = Field(default_factory=list)


class SampleDecision(BaseModel):
    sample_id: str
    event_id: int
    eligible: bool
    reason: str


def qualify_samples(candidates: list[SampleCandidate]) -> list[SampleDecision]:
    """按事件族去重，并阻断时间/证据/模型/重叠不合格样本。"""

    decisions: list[SampleDecision] = []
    accepted_families: set[str] = set()
    accepted_windows: dict[str, list[tuple[datetime, datetime]]] = {}
    ordered = sorted(
        candidates,
        key=lambda item: (
            item.available_at is None,
            item.available_at.isoformat() if item.available_at else "",
            item.sample_id,
        ),
    )
    for item in ordered:
        reason = _ineligibility_reason(item, accepted_families, accepted_windows)
        eligible = reason is None
        decisions.append(
            SampleDecision(
                sample_id=item.sample_id,
                event_id=item.event_id,
                eligible=eligible,
                reason=reason or "eligible",
            )
        )
        if eligible:
            accepted_families.add(item.event_family_id)
            accepted_windows.setdefault(item.application_key, []).append((item.window_start, item.window_end))  # type: ignore[arg-type]
    return decisions


def _ineligibility_reason(
    item: SampleCandidate,
    accepted_families: set[str],
    accepted_windows: dict[str, list[tuple[datetime, datetime]]],
) -> str | None:
    """依次检查事件的可见时间、事实类型和数据质量，返回首个不能纳入研究的原因。"""
    if item.available_at is None:
        return "missing_available_at"
    if item.fact_state not in {"fact", "confirmed_arrangement"}:
        return "unsupported_fact_state"
    if not item.evidence_verified:
        return "unverified_evidence"
    if item.generated_by_model and not item.model_output_verified:
        return "unverified_model_output"
    if not item.market_data_available or item.window_start is None or item.window_end is None:
        return "missing_market_window"
    if item.window_start < item.available_at:
        return "future_leakage"
    if item.event_family_id in accepted_families:
        return "duplicate_event_family"
    if item.interference_event_ids:
        return "interference_event"
    for start, end in accepted_windows.get(item.application_key, []):
        if item.window_start <= end and item.window_end >= start:
            return "overlapping_window"
    return None


class StudyObservation(BaseModel):
    sample_id: str
    move: float
    expected_direction: Literal[-1, 1] | None = None
    eligible: bool = True
    exclusion_reason: str | None = None


class EventStudyResult(BaseModel):
    result_type: Literal["event_study"] = "event_study"
    eligibility_state: str
    sample_count: int
    average_move: float | None = None
    median_move: float | None = None
    hit_rate: float | None = None
    hit_rate_denominator: int = 0
    exclusion_reasons: dict[str, int] = Field(default_factory=dict)
    calculation_version: str = "p4-event-study-v1"
    limitations: list[str] = Field(default_factory=list)


def calculate_event_study(
    observations: list[StudyObservation],
    *,
    minimum_samples: int,
) -> EventStudyResult:
    """只用合格且变动值有限的事件计算统计量，单独统计排除原因和样本不足状态。"""
    if minimum_samples <= 0:
        raise ValueError("minimum_samples 必须为正整数")
    included = [item for item in observations if item.eligible and math.isfinite(item.move)]
    excluded = Counter(
        item.exclusion_reason or "not_eligible" for item in observations if not item.eligible
    )
    if not included:
        return EventStudyResult(
            eligibility_state="insufficient_evidence",
            sample_count=0,
            exclusion_reasons=dict(excluded),
            limitations=["没有合格历史样本，未生成统计结论"],
        )
    signal_samples = [item for item in included if item.expected_direction is not None]
    hits = sum(1 for item in signal_samples if item.move * int(item.expected_direction) > 0)
    state = "formal_validation" if len(included) >= minimum_samples else "exploratory"
    limitations = ["历史平均反应不代表下一次事件的必然结果"]
    if state == "exploratory":
        limitations.append(f"有效样本少于当前研究规则要求的 {minimum_samples} 个")
    if not signal_samples:
        limitations.append("没有有效方向信号，不计算方向命中率")
    return EventStudyResult(
        eligibility_state=state,
        sample_count=len(included),
        average_move=round(statistics.fmean(item.move for item in included), 8),
        median_move=round(statistics.median(item.move for item in included), 8),
        hit_rate=round(hits / len(signal_samples), 8) if signal_samples else None,
        hit_rate_denominator=len(signal_samples),
        exclusion_reasons=dict(excluded),
        limitations=limitations,
    )


class CorrelationResult(BaseModel):
    result_type: Literal["historical_correlation"] = "historical_correlation"
    eligibility_state: str
    sample_count: int
    coefficient: float | None = None
    method: str = "pearson"
    calculation_version: str = "p4-historical-correlation-v1"
    limitations: list[str] = Field(default_factory=list)


def calculate_historical_correlation(
    pairs: list[tuple[float, float]],
    *,
    minimum_samples: int,
) -> CorrelationResult:
    """按成对有效的观测计算历史相关性，区分样本不足与序列缺乏波动。"""
    if minimum_samples <= 1:
        raise ValueError("minimum_samples 必须大于 1")
    valid = [(x, y) for x, y in pairs if math.isfinite(x) and math.isfinite(y)]
    if len(valid) < 2:
        return CorrelationResult(
            eligibility_state="insufficient_evidence",
            sample_count=len(valid),
            limitations=["可比样本不足，未生成相关系数"],
        )
    xs, ys = zip(*valid)
    mean_x, mean_y = statistics.fmean(xs), statistics.fmean(ys)
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in valid)
    denominator = math.sqrt(
        sum((x - mean_x) ** 2 for x in xs) * sum((y - mean_y) ** 2 for y in ys)
    )
    if denominator == 0:
        return CorrelationResult(
            eligibility_state="insufficient_variation",
            sample_count=len(valid),
            limitations=["至少一个序列没有变化，相关系数无定义"],
        )
    state = "formal_validation" if len(valid) >= minimum_samples else "exploratory"
    limitations = ["相关性描述统计关系，不代表因果关系"]
    if state == "exploratory":
        limitations.append(f"有效样本少于当前研究规则要求的 {minimum_samples} 个")
    return CorrelationResult(
        eligibility_state=state,
        sample_count=len(valid),
        coefficient=round(numerator / denominator, 8),
        limitations=limitations,
    )
