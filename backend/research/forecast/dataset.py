"""按可见时点生成特征和标签，按时间分割训练与测试样本以避免未来数据泄漏。"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from typing import Iterable

from backend.research.forecast.contracts import (
    FeatureSnapshot,
    FeatureValue,
    ForecastDataset,
    ForecastObservation,
    ForecastSample,
    ForecastTarget,
    TimeSplit,
)

BUILDER_VERSION = "p5-direction-dataset-v1"


def _digest(prefix: str, payload: object) -> str:
    raw = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":")
    )
    return f"{prefix}:{hashlib.sha256(raw.encode()).hexdigest()[:24]}"


def _direction(change: float, flat_threshold: float) -> str:
    if change > flat_threshold:
        return "up"
    if change < -flat_threshold:
        return "down"
    return "flat"


def build_direction_dataset(
    target: ForecastTarget,
    observations: Iterable[ForecastObservation],
    *,
    qualification: str,
    flat_threshold: float = 0.0,
) -> ForecastDataset:
    """只用截止时点已可用的当前/滞后值构建方向标签。

    正式样本要求每个输入和标签都具有可信 ``available_at``。测试/探索样本可以
    验证工程链路，但缺失时间会显式保留为限制且永远不会升级为正式样本。
    """

    if target.forecast_type != "direction":
        raise ValueError("方向数据集只能用于direction预测目标")
    if qualification not in {"formal", "exploratory", "development_test"}:
        raise ValueError("数据集资格必须是 formal/exploratory/development_test")
    rows = sorted(observations, key=lambda item: item.observed_at)
    samples: list[ForecastSample] = []
    offset = target.observation_count
    for index, current in enumerate(rows):
        future = rows[index + offset] if index + offset < len(rows) else None
        previous = rows[index - 1] if index else None
        reasons: list[str] = []
        if current.value is None:
            reasons.append("当前目标观测缺失")
        if future is None:
            reasons.append("标签观察窗口尚未实现")
        elif future.value is None:
            reasons.append("标签目标观测缺失")
        if qualification == "formal" and current.available_at is None:
            reasons.append("正式样本缺少当前观测available_at")
        if qualification == "formal" and future is not None and future.available_at is None:
            reasons.append("正式样本缺少标签实现available_at")

        cutoff = current.available_at or current.observed_at
        features = [
            FeatureValue(
                name="current_level",
                value=current.value,
                observed_at=current.observed_at,
                available_at=current.available_at,
                source=current.source,
                source_version=current.source_version,
                quality_status=current.quality_status,
                missing_reason="数据缺失" if current.value is None else None,
            )
        ]
        if previous is not None:
            previous_available = previous.available_at or previous.observed_at
            if previous_available <= cutoff:
                features.append(
                    FeatureValue(
                        name="previous_change",
                        value=(
                            current.value - previous.value
                            if current.value is not None and previous.value is not None
                            else None
                        ),
                        observed_at=current.observed_at,
                        available_at=current.available_at,
                        source=current.source,
                        source_version=current.source_version,
                        quality_status=current.quality_status,
                        missing_reason=(
                            "当前或上一观测缺失"
                            if current.value is None or previous.value is None
                            else None
                        ),
                    )
                )
        snapshot_payload = [feature.model_dump(mode="json") for feature in features]
        snapshot = FeatureSnapshot(
            snapshot_id=_digest(
                "feature",
                {"target": target.target_key, "cutoff": cutoff, "features": snapshot_payload},
            ),
            target_key=target.target_key,
            as_of=current.observed_at,
            data_cutoff_at=cutoff,
            features=features,
            limitations=(
                ["缺少历史available_at，仅限开发测试或探索性链路"]
                if current.available_at is None
                else []
            ),
        )
        label_change = (
            future.value - current.value
            if future is not None and future.value is not None and current.value is not None
            else None
        )
        label_realized_at = (
            (future.available_at or future.observed_at) if future is not None else None
        )
        sample_payload = {
            "target": target.target_key,
            "as_of": current.observed_at,
            "future": future.observed_at if future else None,
            "source_version": current.source_version,
        }
        samples.append(
            ForecastSample(
                sample_id=_digest("sample", sample_payload),
                target_key=target.target_key,
                as_of=current.observed_at,
                data_cutoff_at=cutoff,
                label_realized_at=label_realized_at,
                label_direction=(
                    _direction(label_change, flat_threshold) if label_change is not None else None
                ),
                label_change=label_change,
                feature_snapshot=snapshot,
                qualification=qualification if not reasons else "ineligible",
                eligible=not reasons,
                exclusion_reasons=reasons,
            )
        )

    config = {
        "target_key": target.target_key,
        "observation_count": target.observation_count,
        "flat_threshold": flat_threshold,
        "qualification": qualification,
        "builder_version": BUILDER_VERSION,
        "source_versions": sorted({item.source_version for item in rows}),
    }
    dataset_version = _digest(
        "dataset",
        {"config": config, "samples": [sample.model_dump(mode="json") for sample in samples]},
    )
    limitations = []
    if qualification != "formal":
        limitations.append("非正式数据集，不得作为正式模型效果或生产预测依据")
    if any(item.available_at is None for item in rows):
        limitations.append("部分或全部观测缺少可信历史available_at")
    return ForecastDataset(
        dataset_version=dataset_version,
        target=target,
        qualification=qualification,
        builder_version=BUILDER_VERSION,
        samples=samples,
        created_at=datetime.now(timezone.utc),
        config=config,
        limitations=limitations,
    )


def purged_time_split(
    samples: Iterable[ForecastSample],
    *,
    train_ratio: float = 0.6,
    validation_ratio: float = 0.2,
    embargo: timedelta = timedelta(0),
) -> TimeSplit:
    """按时间顺序切分，并清除标签窗口跨越下一分组起点的样本。"""

    if not 0 < train_ratio < 1 or not 0 < validation_ratio < 1:
        raise ValueError("切分比例必须位于0和1之间")
    if train_ratio + validation_ratio >= 1:
        raise ValueError("训练与验证比例之和必须小于1")
    if embargo < timedelta(0):
        raise ValueError("embargo 不得为负")
    eligible = sorted(
        (sample for sample in samples if sample.eligible), key=lambda item: item.data_cutoff_at
    )
    if len({s.target_key for s in eligible}) > 1:
        raise ValueError("不得混合目标进行时间切分")
    if len({s.data_cutoff_at for s in eligible}) != len(eligible):
        raise ValueError("同一预测时点须先去重")
    for sample in eligible:
        snapshot = sample.feature_snapshot
        if (
            sample.label_realized_at is None
            or sample.label_realized_at <= sample.data_cutoff_at
            or snapshot is None
            or snapshot.data_cutoff_at > sample.data_cutoff_at
            or any(
                f.available_at is None
                or f.available_at > sample.data_cutoff_at
                or f.observed_at > sample.data_cutoff_at
                for f in snapshot.features
            )
        ):
            raise ValueError("时间切分拒绝未来特征、未知可用时间或已知标签")
    if len(eligible) < 3:
        raise ValueError("至少需要3个合格样本进行时间切分")
    train_end = max(1, int(len(eligible) * train_ratio))
    validation_end = max(train_end + 1, int(len(eligible) * (train_ratio + validation_ratio)))
    validation_end = min(validation_end, len(eligible) - 1)
    train = eligible[:train_end]
    validation = eligible[train_end:validation_end]
    test = eligible[validation_end:]
    purged: list[str] = []

    def purge_before(group: list[ForecastSample], boundary: datetime) -> list[ForecastSample]:
        kept: list[ForecastSample] = []
        for sample in group:
            if sample.label_realized_at is None or sample.label_realized_at >= boundary:
                purged.append(sample.sample_id)
            else:
                kept.append(sample)
        return kept

    if validation:
        train = purge_before(train, validation[0].data_cutoff_at)
    if test:
        validation = purge_before(validation, test[0].data_cutoff_at)
    embargoed = []
    for group in (validation, test):
        boundary = group[0].data_cutoff_at
        removed = [s for s in group if s.data_cutoff_at < boundary + embargo]
        embargoed.extend(s.sample_id for s in removed)
        group[:] = [s for s in group if s not in removed]
    if not train or not validation or not test:
        raise ValueError("清除重叠标签窗口后训练/验证/测试集必须均非空")
    return TimeSplit(
        train=train,
        validation=validation,
        test=test,
        purged_sample_ids=purged,
        embargoed_sample_ids=embargoed,
    )
