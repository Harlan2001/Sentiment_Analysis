"""按本地交易日历和当时可见的行情计算事件窗口收益，统计样本覆盖情况。"""

from __future__ import annotations

import hashlib
import json
import math
import re
import statistics
from collections import Counter
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VERSION = "p4-point-in-time-event-study-v2"
WINDOWS = {"T": 0, "T+1": 1, "T+5": 5, "T+20": 20}
MIN_SAMPLES = 20


def aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("P4 时间必须带时区，不猜测本地时间")
    return value


class TradingCalendar(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_scope: Literal["cgb", "credit", "futures", "ust"]
    timezone: str
    marks: list[datetime]
    source: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    source_urls: list[str] = Field(min_length=1)
    valuation_time_verified: bool = False
    limitations: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_marks(self):
        ZoneInfo(self.timezone)
        values = [aware(value) for value in self.marks]
        utc = [v.astimezone(ZoneInfo("UTC")) for v in values]
        dates = [v.astimezone(ZoneInfo(self.timezone)).date() for v in values]
        if utc != sorted(utc) or len(set(dates)) != len(dates):
            raise ValueError("日历必须显式有序且每本地交易日仅一个估值时刻")
        return self


class MarketMark(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    asset_scope: Literal["cgb", "credit", "futures", "ust"]
    instrument_id: str
    metric: Literal["yield", "credit_spread", "futures_price", "member_positions"]
    value: float | None
    unit: Literal["percent", "bp", "price_per_100_face", "contracts", "ratio"]
    observed_at: datetime
    available_at: datetime
    retrieved_at: datetime
    available_at_basis: Literal[
        "source_published_at", "client_recorded_at", "first_seen_at_retrieval"
    ]
    observed_at_precision: Literal["datetime", "date"] = "datetime"
    source: str = Field(min_length=1)
    source_version: str = Field(min_length=1)
    quality_status: Literal["available", "validation_only", "partial", "missing", "invalid"]
    row_reference: str | None = None
    contract: str | None = None
    curve_id: str | None = None
    benchmark_id: str | None = None
    tenor: str | None = None
    quality_issues: list[str] = Field(default_factory=list)

    _times = field_validator("observed_at", "available_at", "retrieved_at")(aware)


class StudySignal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sample_id: str
    application_id: int
    factor_id: int
    event_id: int
    family_id: int
    news_id: int
    pub_time: str
    available_at: datetime
    approval_at: datetime
    asset_scope: Literal["cgb", "credit", "futures", "ust"]
    instrument_id: str
    target_metric: Literal["yield", "credit_spread", "futures_price"]
    horizon: str
    expected_direction: Literal["up", "down"]
    approved: bool
    source_fingerprint: str
    available_at_verified: bool = False
    # 研究窗口必须显式映射，因子分析中的自由文本期限不能直接换算。
    direction_windows: list[Literal["T", "T+1", "T+5", "T+20"]] = Field(default_factory=list)

    _times = field_validator("available_at", "approval_at")(aware)


def aligned_windows(signal: StudySignal, calendar: TradingCalendar, cutoff: datetime) -> dict:
    """从事件首次可见后的首个交易时点起算各观察窗口，排除截止时尚未到期的窗口。"""
    aware(cutoff)
    event = signal.available_at.astimezone(ZoneInfo("UTC"))
    stamps = [m.astimezone(ZoneInfo("UTC")) for m in calendar.marks]
    index = next((i for i, m in enumerate(stamps) if m >= event), None)
    result = {}
    for label, offset in WINDOWS.items():
        end = stamps[index + offset] if index is not None and index + offset < len(stamps) else None
        baseline = stamps[index - 1] if index is not None and index > 0 else None
        errors = []
        if index is None or end is None:
            errors.append("calendar_coverage_incomplete")
        if baseline is None:
            errors.append("baseline_calendar_missing")
        if end is None or end > cutoff:
            errors.append("future_window_incomplete")
        result[label] = {
            "baseline_at": baseline,
            "end_at": end,
            "issues": errors,
            "baseline_rule": "previous_session_mark_before_information",
            "T_rule": "first_series_mark_at_or_after_information",
        }
    return result


def _select_mark(marks, signal, stamp, calendar, cutoff, *, baseline):
    """在目标市场的当地交易日内选择可用观测，基准值还需满足事件发生前的可见性要求。"""
    if stamp is None:
        return None, ["missing_market_window"]
    day = stamp.astimezone(ZoneInfo(calendar.timezone)).date()
    candidates = [
        m
        for m in marks
        if m.asset_scope == signal.asset_scope
        and m.instrument_id == signal.instrument_id
        and m.metric == signal.target_metric
        and m.observed_at.astimezone(ZoneInfo(calendar.timezone)).date() == day
    ]
    if not candidates:
        return None, ["missing_baseline_mark" if baseline else "missing_endpoint_mark"]
    # 修订值需符合观测时点，不能仅凭最后抓取时间选取。
    versions = {(m.source, m.source_version, m.value, m.observed_at) for m in candidates}
    if len(versions) > 1:
        return None, ["ambiguous_market_versions"]
    point = candidates[0]
    errors = []
    if point.quality_status != "available" or point.quality_issues:
        errors.append("market_quality_not_qualified")
    if point.available_at_basis == "first_seen_at_retrieval":
        errors.append("historical_availability_unverified")
    if point.observed_at_precision != "datetime":
        errors.append("date_only_market_mark")
    if point.observed_at != stamp:
        errors.append("observation_time_mismatch")
    if not point.observed_at <= point.available_at <= point.retrieved_at:
        errors.append("market_time_order_invalid")
    if point.available_at > cutoff or point.retrieved_at > cutoff:
        errors.append("market_after_cutoff")
    if baseline and point.available_at > signal.available_at:
        errors.append("baseline_not_available_before_event")
    if point.value is None or not math.isfinite(point.value):
        errors.append("missing_or_nonfinite_market_value")
    return point, errors


def metric_move(signal: StudySignal, start: MarketMark, end: MarketMark) -> tuple[float, str, str]:
    """核对起止观测属于同一标的和指标，按资产对应的量纲计算变动与方向。"""
    if any(
        (p.asset_scope, p.instrument_id, p.metric)
        != (signal.asset_scope, signal.instrument_id, signal.target_metric)
        for p in (start, end)
    ):
        raise ValueError("market_identity_mismatch")
    allowed = {
        "cgb": "yield",
        "ust": "yield",
        "credit": "credit_spread",
        "futures": "futures_price",
    }
    if allowed[signal.asset_scope] != signal.target_metric:
        raise ValueError("asset_metric_mismatch")
    if signal.target_metric == "yield":
        if start.unit != "percent" or end.unit != "percent":
            raise ValueError("yield_unit_mismatch")
        return (end.value - start.value) * 100, "bp", "yield_end_minus_baseline_times_100"
    if signal.target_metric == "credit_spread":
        if start.unit != "bp" or end.unit != "bp":
            raise ValueError("spread_unit_mismatch")
        if (
            not start.curve_id
            or not start.benchmark_id
            or (start.curve_id, start.benchmark_id) != (end.curve_id, end.benchmark_id)
        ):
            raise ValueError("credit_curve_or_benchmark_mismatch")
        return end.value - start.value, "bp", "matched_spread_end_minus_baseline"
    if start.unit != "price_per_100_face" or end.unit != start.unit:
        raise ValueError("futures_price_unit_mismatch")
    if not start.contract or start.contract != end.contract:
        raise ValueError("futures_contract_roll_unverified")
    if start.value <= 0 or end.value <= 0:
        raise ValueError("invalid_futures_price")
    return (end.value / start.value - 1) * 100, "percent", "same_contract_price_return_percent"


def derive_spread(credit: MarketMark, government: MarketMark, *, benchmark_id: str) -> MarketMark:
    """按相同期限和时点配对信用债与基准收益率，计算两者的利差。"""
    if credit.asset_scope != "credit" or government.asset_scope != "cgb" or not benchmark_id:
        raise ValueError("spread_component_asset_mismatch")
    if (
        credit.metric != government.metric
        or credit.metric != "yield"
        or credit.unit != government.unit
        or credit.unit != "percent"
    ):
        raise ValueError("spread_components_must_be_percent_yields")
    tenor = credit.tenor or credit.instrument_id
    benchmark_tenor = government.tenor or government.instrument_id
    if (
        credit.observed_at != government.observed_at
        or tenor != benchmark_tenor
        or re.fullmatch(r"[1-9][0-9]*(?:D|M|Y)", tenor) is None
    ):
        raise ValueError("spread_components_tenor_or_time_mismatch")
    if any(not p.observed_at <= p.available_at <= p.retrieved_at for p in [credit, government]):
        raise ValueError("spread_component_time_order_invalid")
    if not credit.curve_id or credit.value is None or government.value is None:
        raise ValueError("spread_components_missing")
    values = credit.model_dump()
    values.update(
        metric="credit_spread",
        unit="bp",
        value=(credit.value - government.value) * 100,
        available_at=max(credit.available_at, government.available_at),
        retrieved_at=max(credit.retrieved_at, government.retrieved_at),
        benchmark_id=benchmark_id,
        tenor=tenor,
        observed_at_precision="date"
        if "date" in {credit.observed_at_precision, government.observed_at_precision}
        else "datetime",
        source=credit.source + "+" + government.source,
        source_version=hashlib.sha256(
            (credit.source_version + "|" + government.source_version).encode()
        ).hexdigest(),
        quality_status="available"
        if credit.quality_status == government.quality_status == "available"
        else "validation_only",
        quality_issues=sorted(set(credit.quality_issues + government.quality_issues)),
        available_at_basis="first_seen_at_retrieval"
        if "first_seen_at_retrieval" in {credit.available_at_basis, government.available_at_basis}
        else "client_recorded_at",
    )
    return MarketMark(**values)


def _wilson(hits, n):
    if n == 0:
        return None
    z = 1.95996398454
    p = hits / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    radius = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return [max(0, center - radius), min(1, center + radius)]


def summarize(samples: list[dict], diagnostics: list[dict]) -> dict:
    """分开统计有效观测与可判定方向的样本，提供变动分布和方向命中情况。"""
    moves = [s["move"] for s in samples]
    n = len(moves)
    directional = [s for s in samples if s["direction_eligible"]]
    hits = sum(s["move"] * (1 if s["expected_direction"] == "up" else -1) > 0 for s in directional)
    counts = Counter(
        "up" if s["move"] > 0 else "down" if s["move"] < 0 else "flat" for s in directional
    )
    volatility = statistics.stdev(moves) if n > 1 else None
    mean = statistics.fmean(moves) if n else None
    mean_interval = (
        [
            mean - 1.95996398454 * volatility / math.sqrt(n),
            mean + 1.95996398454 * volatility / math.sqrt(n),
        ]
        if n >= MIN_SAMPLES and volatility is not None
        else None
    )
    excluded = [d for d in diagnostics if not d["included"]]
    return {
        "eligibility_state": "sufficient_descriptive_samples"
        if n >= MIN_SAMPLES and len(directional) >= MIN_SAMPLES
        else "insufficient_samples",
        "minimum_samples": MIN_SAMPLES,
        "candidate_count": len(diagnostics),
        "sample_count": n,
        "excluded_count": len(excluded),
        "hit_count": hits,
        "hit_rate_denominator": len(directional),
        "hit_rate": hits / len(directional) if directional else None,
        "majority_base_denominator": len(directional),
        "majority_base": max(counts.values()) / len(directional) if directional else None,
        "direction_class_counts": dict(counts),
        "average_move": mean,
        "median_move": statistics.median(moves) if moves else None,
        "volatility": volatility,
        "volatility_ddof": 1,
        "uncertainty": {
            "hit_rate_wilson_95": _wilson(hits, len(directional)),
            "mean_normal_approx_95": mean_interval,
            "small_sample": n < MIN_SAMPLES,
            "not_causal": True,
            "no_forecast_or_strategy_qualification": True,
        },
        "exclusion_reasons": dict(Counter(d["reasons"][0] for d in excluded)),
        "diagnostic_reason_counts": dict(Counter(r for d in diagnostics for r in d["reasons"])),
        "direction_exclusion_counts": {
            "application_horizon_unmapped": sum(not s["direction_eligible"] for s in samples)
        },
        "sample_ids": [s["sample_id"] for s in samples],
    }


def study_application(
    signals: list[StudySignal], marks: list[MarketMark], calendar: TradingCalendar, cutoff: datetime
) -> dict:
    """以同一因子应用为单位对齐事件与市场窗口，对每个窗口分别保留有效样本和排除原因。"""
    if not signals:
        raise ValueError("应用必须至少有一个经过验证的事件来源")
    first = signals[0]
    identity = (
        "application_id",
        "factor_id",
        "asset_scope",
        "instrument_id",
        "target_metric",
        "horizon",
    )
    if any(any(getattr(s, k) != getattr(first, k) for k in identity) for s in signals):
        raise ValueError("禁止合并不同 factor_application")
    if calendar.asset_scope != first.asset_scope:
        raise ValueError("日历资产不匹配")
    windows = {}
    methods = {
        "yield": "yield_end_minus_baseline_times_100",
        "credit_spread": "matched_spread_end_minus_baseline",
        "futures_price": "same_contract_price_return_percent",
    }
    for label in WINDOWS:
        samples = []
        diagnostics = []
        families = set()
        accepted = []
        for signal in sorted(
            signals, key=lambda s: (s.pub_time, s.news_id, s.sample_id), reverse=True
        ):
            alignment = aligned_windows(signal, calendar, cutoff)[label]
            reasons = list(alignment["issues"])
            if not signal.approved:
                reasons.append("application_or_review_not_approved")
            if not signal.available_at_verified:
                reasons.append("event_historical_availability_unverified")
            if signal.available_at > cutoff:
                reasons.append("information_after_cutoff")
            if signal.instrument_id == "ALL":
                reasons.append("unresolved_instrument_scope")
            if not calendar.valuation_time_verified:
                reasons.append("series_valuation_time_unverified")
            start, e1 = _select_mark(
                marks, signal, alignment["baseline_at"], calendar, cutoff, baseline=True
            )
            end, e2 = _select_mark(
                marks, signal, alignment["end_at"], calendar, cutoff, baseline=False
            )
            reasons.extend(e1 + e2)
            if signal.family_id in families:
                reasons.append("duplicate_event_family")
            if (
                alignment["baseline_at"]
                and alignment["end_at"]
                and any(
                    alignment["baseline_at"] <= b and alignment["end_at"] >= a for a, b in accepted
                )
            ):
                reasons.append("overlapping_event_window")
            move = None
            unit = "bp" if signal.target_metric != "futures_price" else "percent"
            method = methods[signal.target_metric]
            if not reasons:
                try:
                    move, unit, method = metric_move(signal, start, end)
                except ValueError as exc:
                    reasons.append(str(exc))
            included = not reasons
            diagnostics.append(
                {
                    "sample_id": signal.sample_id,
                    "event_id": signal.event_id,
                    "family_id": signal.family_id,
                    "available_at": signal.available_at.isoformat(),
                    "review_approved_at": signal.approval_at.isoformat(),
                    "baseline_at": alignment["baseline_at"].isoformat()
                    if alignment["baseline_at"]
                    else None,
                    "end_at": alignment["end_at"].isoformat() if alignment["end_at"] else None,
                    "included": included,
                    "move": move,
                    "reasons": list(dict.fromkeys(reasons)),
                    "source_fingerprint": signal.source_fingerprint,
                    "market_references": [
                        {
                            "source": m.source,
                            "version": m.source_version,
                            "row_reference": m.row_reference,
                        }
                        for m in [start, end]
                        if m
                    ],
                }
            )
            if included:
                samples.append(
                    {
                        "sample_id": signal.sample_id,
                        "move": move,
                        "expected_direction": signal.expected_direction,
                        "direction_eligible": label in signal.direction_windows,
                    }
                )
                families.add(signal.family_id)
                accepted.append((alignment["baseline_at"], alignment["end_at"]))
        windows[label] = {
            **summarize(samples, diagnostics),
            "unit": unit,
            "method": method,
            "diagnostics": diagnostics,
            "market_sample_count": len(samples),
            "interpretation": "retrospective_event_reaction_not_live_prediction",
        }
    return {
        "application_id": first.application_id,
        "factor_id": first.factor_id,
        "asset_scope": first.asset_scope,
        "instrument_id": first.instrument_id,
        "target_metric": first.target_metric,
        "application_horizon": first.horizon,
        "eligibility_state": "insufficient_samples"
        if any(v["eligibility_state"] == "insufficient_samples" for v in windows.values())
        else "sufficient_descriptive_samples",
        "windows": windows,
        "calculation_version": VERSION,
        "source_event_count": len({s.event_id for s in signals}),
        "calendar_source": {
            "source": calendar.source,
            "version": calendar.source_version,
            "urls": calendar.source_urls,
        },
        "limitations": [
            "Different windows and factor applications are never pooled as independent events.",
            "Post-hoc approved classification is retrospective; it is not a live historical signal.",
            "Direction hit rates require an explicit compatible application-horizon mapping.",
        ],
    }


def dataset_hash(value) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()
