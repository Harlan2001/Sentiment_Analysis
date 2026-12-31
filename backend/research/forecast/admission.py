"""根据预测截止时点可见的样本核验目标资格，记录数据缺口和准入依据。"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from backend.research.event_study import _select_mark, dataset_hash, metric_move
from backend.research.forecast.baseline import train_majority_direction
from backend.research.forecast.contracts import FeatureSnapshot, FeatureValue, ForecastSample
from backend.research.forecast.dataset import purged_time_split

VERSION = "p5-admission-v2"
FLOOR = datetime(2026, 9, 14, tzinfo=ZoneInfo("Asia/Shanghai"))
MINIMUM = {"independent_events": 60, "train": 20, "validation": 10, "test": 10}
ASSETS = {
    "cn_gov_bond": "cgb",
    "credit_bond": "credit",
    "cn_treasury_futures": "futures",
    "us_treasury": "ust",
}


def instrument_key(target):
    return target.instrument_id.removeprefix("CN_GB_").removeprefix("UST_")


def samples_for_target(target, signals, marks, calendar, cutoff, p4):
    """按预测目标对齐因子信号和到期行情，按事件家族去重并记录不合格样本的原因。"""
    samples = []
    diagnostics = []
    families = set()
    label = "T+" + str(target.observation_count)
    applications = {a["application_id"]: a for a in p4["applications"]}
    for source in sorted(signals, key=lambda s: (s.pub_time, s.news_id), reverse=True):
        if (
            source.asset_scope != ASSETS[target.asset_scope]
            or source.instrument_id != instrument_key(target)
            or source.target_metric != target.target_metric
        ):
            continue
        reasons = []
        pub = datetime.fromisoformat(source.pub_time).replace(tzinfo=ZoneInfo("Asia/Shanghai"))
        if not FLOOR <= pub <= cutoff:
            reasons.append("news_outside_recent_window")
        study = applications.get(source.application_id, {}).get("windows", {}).get(label, {})
        if (
            study.get("eligibility_state") != "sufficient_descriptive_samples"
            or study.get("sample_count", 0) < 20
        ):
            reasons.append("p4_not_qualified")
        if not source.approved or not source.available_at_verified:
            reasons.append("event_point_in_time_unverified")
        if source.family_id in families:
            reasons.append("duplicate_event_family")
        families.add(source.family_id)
        known_at = max(source.available_at, source.approval_at)
        if known_at > cutoff:
            reasons.append("feature_approval_after_cutoff")
        if not calendar.valuation_time_verified:
            reasons.append("calendar_valuation_unverified")
        index = next((i for i, m in enumerate(calendar.marks) if m >= known_at), None)
        start_at = calendar.marks[index] if index is not None else None
        end_at = (
            calendar.marks[index + target.observation_count]
            if index is not None and index + target.observation_count < len(calendar.marks)
            else None
        )
        if end_at is None:
            reasons.append("calendar_window_missing")
        if end_at is not None and end_at > cutoff:
            reasons.append("label_window_unrealized")
        start, e1 = _select_mark(marks, source, start_at, calendar, cutoff, baseline=False)
        end, e2 = _select_mark(marks, source, end_at, calendar, cutoff, baseline=False)
        reasons.extend(e1 + e2)
        prediction_at = max(known_at, start.available_at) if start else known_at
        if end and (end.observed_at <= prediction_at or end.available_at <= prediction_at):
            reasons.append("label_not_future_of_prediction")
        features = []
        if start:
            features.append(
                FeatureValue(
                    name="current_level",
                    value=start.value,
                    observed_at=start.observed_at,
                    available_at=start.available_at,
                    source=start.source,
                    source_version=start.source_version,
                    quality_status=start.quality_status,
                )
            )
        if any(
            f.available_at is None
            or f.available_at > prediction_at
            or f.observed_at > prediction_at
            for f in features
        ):
            reasons.append("feature_not_available_at_prediction")
        move = None
        if not reasons:
            try:
                move, _, _ = metric_move(source, start, end)
            except ValueError as exc:
                reasons.append(str(exc))
        fingerprint = dataset_hash(
            {
                "source": source.model_dump(mode="json"),
                "target": target.target_key,
                "cutoff": str(cutoff),
            }
        )
        snapshot = FeatureSnapshot(
            snapshot_id="p5-feature:" + fingerprint,
            target_key=target.target_key,
            as_of=prediction_at,
            data_cutoff_at=prediction_at,
            features=features,
            calculation_version=VERSION,
        )
        sample = ForecastSample(
            sample_id="p5-sample:" + fingerprint,
            target_key=target.target_key,
            as_of=prediction_at,
            data_cutoff_at=prediction_at,
            label_realized_at=end.available_at if end else None,
            label_change=move,
            label_direction=("up" if move > 0 else "down" if move < 0 else "flat")
            if move is not None
            else None,
            feature_snapshot=snapshot,
            qualification="development_test" if not reasons else "ineligible",
            eligible=not reasons,
            exclusion_reasons=sorted(set(reasons)),
        )
        samples.append(sample)
        diagnostics.append(
            {
                "sample_id": sample.sample_id,
                "event_id": source.event_id,
                "family_id": source.family_id,
                "application_id": source.application_id,
                "source_sha256": source.source_fingerprint,
                "news_id": source.news_id,
                "pub_time": source.pub_time,
                "feature_available_at": known_at.isoformat(),
                "prediction_at": prediction_at.isoformat(),
                "label_end_at": end_at.isoformat() if end_at else None,
                "reasons": sample.exclusion_reasons,
            }
        )
    return samples, diagnostics


def qualify_target(target, samples, diagnostics, *, cutoff, fingerprint):
    """核对独立事件数量和时间切分条件，仅为符合要求的样本训练基准模型。"""
    eligible = [s for s in samples if s.eligible]
    reasons = []
    split = None
    model = None
    if len(eligible) < MINIMUM["independent_events"]:
        reasons.append("insufficient_samples")
    if not samples:
        reasons.append("no_exact_approved_application")
    if target.forecast_type in {"probability", "magnitude", "interval"}:
        reasons.append("independent_calibration_missing")
    if not reasons:
        try:
            split = purged_time_split(eligible, embargo=timedelta(days=1))
            if any(len(getattr(split, k)) < MINIMUM[k] for k in ["train", "validation", "test"]):
                reasons.append("insufficient_samples_after_purge_embargo")
        except ValueError:
            reasons.append("insufficient_samples_after_purge_embargo")
    if not reasons:
        model = train_majority_direction(
            split.train,
            target_key=target.target_key,
            dataset_version="p5-data:" + fingerprint,
            environment="development_test",
        )
    numeric = target.forecast_type in {"probability", "magnitude", "interval"}
    return {
        "forecast_version": "p5-result:" + fingerprint,
        "target_key": target.target_key,
        "asset_scope": target.asset_scope,
        "instrument_id": target.instrument_id,
        "target_metric": target.target_metric,
        "forecast_horizon": target.horizon,
        "forecast_type": target.forecast_type,
        "result_state": "target_not_enabled"
        if numeric
        else "insufficient_samples"
        if reasons
        else "normal",
        "target_direction": model.predicted_direction
        if model and target.forecast_type == "direction"
        else None,
        "probability": None,
        "expected_move": None,
        "prediction_interval": None,
        "dataset_version": "p5-data:" + fingerprint,
        "model_version": model.model_version if model else None,
        "environment": "development_test",
        "provenance": "back_simulated",
        "generated_at": cutoff.isoformat(),
        "data_cutoff_at": cutoff.isoformat(),
        "qualification": {
            "candidate_count": len(samples),
            "eligible_count": len(eligible),
            "minimum": MINIMUM,
            "reasons": reasons,
            "exclusions": dict(Counter(r for s in samples for r in s.exclusion_reasons)),
            "split_counts": {k: len(getattr(split, k)) for k in ["train", "validation", "test"]}
            if split
            else None,
            "purged_ids": split.purged_sample_ids if split else [],
            "embargoed_ids": split.embargoed_sample_ids if split else [],
            "embargo": "1 calendar day after each held-out boundary; earlier overlapping labels purged",
            "calibration_state": "not_calibrated",
            "formal_qualification": False,
        },
        "reason": "拒绝：" + ", ".join(reasons)
        if reasons
        else f"合格训练样本历史多数方向为 {model.predicted_direction}，仅作测试研究基准；未开放校准数值输出",
        "recovery_conditions": [
            "核验P4应用与历史可用时间",
            "接入合格行情和当地日历",
            "补足近期独立事件与无泄漏时间切分",
        ],
        "diagnostics": diagnostics,
        "llm_requests": 0,
        "cost_cny": "0",
        "model": model.model_dump(mode="json") if model else None,
    }
