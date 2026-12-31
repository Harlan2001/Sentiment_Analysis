"""用可复现的方向基准评估预测效果，计算分类指标。"""

from __future__ import annotations

import hashlib
import json
import math
from collections import Counter
from datetime import datetime, timezone
from typing import Iterable

from backend.research.forecast.contracts import (
    BaselineModelArtifact,
    ForecastEvaluation,
    ForecastSample,
    PredictionRecord,
)


def train_majority_direction(
    samples: Iterable[ForecastSample],
    *,
    target_key: str,
    dataset_version: str,
    environment: str = "development_test",
) -> BaselineModelArtifact:
    """仅使用合格训练样本的已知标签，选取出现次数最多的方向作为基准。"""
    labels = [sample.label_direction for sample in samples if sample.eligible and sample.label_direction]
    if not labels:
        raise ValueError("没有可训练的方向标签")
    counts = Counter(labels)
    # 数量相同时优先 flat，避免无依据地制造上涨或下跌方向。
    priority = {"flat": 2, "down": 1, "up": 0}
    selected = max(counts, key=lambda label: (counts[label], priority[label]))
    payload = {
        "target_key": target_key,
        "dataset_version": dataset_version,
        "model_type": "majority_direction",
        "class_counts": dict(sorted(counts.items())),
        "selected": selected,
        "environment": environment,
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:24]
    return BaselineModelArtifact(
        model_version=f"baseline:{digest}",
        target_key=target_key,
        dataset_version=dataset_version,
        predicted_direction=selected,
        class_counts=dict(counts),
        environment=environment,
        status="test_only" if environment == "development_test" else "candidate",
        trained_at=datetime.now(timezone.utc),
        config={"tie_break": "flat_then_down_then_up"},
    )


def predict_baseline(
    artifact: BaselineModelArtifact,
    samples: Iterable[ForecastSample],
) -> list[PredictionRecord]:
    """将训练时确定的基准方向应用到可评价样本，保留目标与模型版本。"""
    return [
        PredictionRecord(
            sample_id=sample.sample_id,
            result_state="normal",
            actual_direction=sample.label_direction,
            predicted_direction=artifact.predicted_direction,
            actual_change=sample.label_change,
        )
        for sample in samples
        if sample.eligible and sample.label_direction is not None
    ]


def evaluate_predictions(
    records: Iterable[PredictionRecord],
    *,
    target_key: str,
    model_version: str,
    dataset_version: str,
) -> ForecastEvaluation:
    """区分有效预测、降级结果和拒绝记录，按实际可比较的样本计算分类表现与覆盖率。"""
    rows = list(records)
    accepted = [row for row in rows if row.result_state in {"normal", "degraded"}]
    directional = [
        row
        for row in accepted
        if row.actual_direction is not None and row.predicted_direction is not None
    ]
    direction_hits = sum(
        row.actual_direction == row.predicted_direction for row in directional
    )
    actual_counts = Counter(row.actual_direction for row in directional)
    probability = [
        row
        for row in accepted
        if row.probability_up is not None and row.actual_direction in {"up", "down"}
    ]
    magnitude = [
        row
        for row in accepted
        if row.actual_change is not None and row.predicted_change is not None
    ]
    intervals = [
        row
        for row in accepted
        if row.actual_change is not None
        and row.interval_lower is not None
        and row.interval_upper is not None
    ]
    squared_probability_errors = [
        (row.probability_up - (1.0 if row.actual_direction == "up" else 0.0)) ** 2
        for row in probability
        if row.probability_up is not None
    ]
    magnitude_errors = [
        row.predicted_change - row.actual_change
        for row in magnitude
        if row.predicted_change is not None and row.actual_change is not None
    ]

    def ratio(numerator: float, denominator: int) -> float | None:
        return round(numerator / denominator, 8) if denominator else None

    evaluation_payload = {
        "target": target_key,
        "model": model_version,
        "dataset": dataset_version,
        "records": [row.model_dump(mode="json") for row in rows],
    }
    digest = hashlib.sha256(
        json.dumps(evaluation_payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()[:24]
    return ForecastEvaluation(
        evaluation_version=f"evaluation:{digest}",
        target_key=target_key,
        model_version=model_version,
        dataset_version=dataset_version,
        total_target_count=len(rows),
        evaluated_count=len(accepted),
        coverage_rate=ratio(len(accepted), len(rows)),
        refusal_count=len(rows) - len(accepted),
        direction_accuracy=ratio(direction_hits, len(directional)),
        majority_baseline=(
            ratio(max(actual_counts.values()), len(directional)) if actual_counts else None
        ),
        brier_score=(
            ratio(sum(squared_probability_errors), len(squared_probability_errors))
            if squared_probability_errors
            else None
        ),
        mae=(
            ratio(sum(abs(error) for error in magnitude_errors), len(magnitude_errors))
            if magnitude_errors
            else None
        ),
        rmse=(
            round(math.sqrt(sum(error**2 for error in magnitude_errors) / len(magnitude_errors)), 8)
            if magnitude_errors
            else None
        ),
        interval_coverage=(
            ratio(
                sum(
                    row.interval_lower <= row.actual_change <= row.interval_upper
                    for row in intervals
                    if row.interval_lower is not None
                    and row.interval_upper is not None
                    and row.actual_change is not None
                ),
                len(intervals),
            )
            if intervals
            else None
        ),
        metric_denominators={
            "direction": len(directional),
            "probability": len(probability),
            "magnitude": len(magnitude),
            "interval": len(intervals),
            "coverage": len(rows),
        },
        limitations=["开发测试模型评价不得进入正式用户预测表现"],
        evaluated_at=datetime.now(timezone.utc),
    )
