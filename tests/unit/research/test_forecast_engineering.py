from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from backend.research.forecast.baseline import (
    evaluate_predictions,
    predict_baseline,
    train_majority_direction,
)
from backend.research.forecast.contracts import (
    ForecastObservation,
    ForecastResult,
    PredictionRecord,
)
from backend.research.forecast.dataset import build_direction_dataset, purged_time_split
from backend.research.forecast.registry import ForecastCapabilityRegistry
from backend.research.forecast.service import ForecastEngineeringService
from backend.research.market_contracts import (
    MarketInstrument,
    MarketObservation,
    MarketQuality,
    MarketSnapshot,
)

UTC = timezone.utc


def observations(count: int = 48, *, with_available_at: bool = True):
    start = datetime(2026, 1, 1, 16, tzinfo=UTC)
    return [
        ForecastObservation(
            observed_at=start + timedelta(days=index),
            available_at=(
                start + timedelta(days=index, hours=2) if with_available_at else None
            ),
            value=2.0 + ((index % 7) - 3) * 0.01 + index * 0.001,
            source="test-source",
            source_version=f"v{index}",
        )
        for index in range(count)
    ]


def target(key: str = "cn_gov_bond:CN_GB_10Y:yield:5D:direction"):
    return ForecastCapabilityRegistry().resolve(key)


def test_registry_keeps_assets_targets_horizons_and_types_independent():
    registry = ForecastCapabilityRegistry()

    assert len(registry.list()) == 90
    assert len(registry.list(asset_scope="us_treasury")) == 45
    assert target().capability_status == "legacy_compatible"
    futures = registry.resolve(
        "cn_treasury_futures:FUT_T:futures_price:1D:direction"
    )
    assert futures.capability_status == "blocked"
    assert "OHLC" in "".join(futures.blockers)
    probability = registry.resolve(
        "us_treasury:UST_10Y:yield:5D:probability"
    )
    assert probability.capability_status == "blocked"
    assert probability.evaluation_methods == ["brier_score", "calibration", "coverage_rate"]


def test_formal_dataset_rejects_missing_available_at_but_test_dataset_isolated():
    rows = observations(with_available_at=False)

    formal = build_direction_dataset(target(), rows, qualification="formal")
    test_only = build_direction_dataset(target(), rows, qualification="development_test")

    assert not formal.eligible_samples
    assert any("available_at" in reason for reason in formal.samples[0].exclusion_reasons)
    assert test_only.eligible_samples
    assert test_only.qualification == "development_test"
    assert "不得作为正式模型效果" in "".join(test_only.limitations)


def test_feature_snapshots_use_only_information_available_by_cutoff_and_are_reproducible():
    rows = observations()
    first = build_direction_dataset(target(), rows, qualification="formal")
    second = build_direction_dataset(target(), rows, qualification="formal")

    assert first.dataset_version == second.dataset_version
    for sample in first.eligible_samples:
        assert sample.feature_snapshot is not None
        assert all(
            feature.available_at is not None
            and feature.available_at <= sample.data_cutoff_at
            for feature in sample.feature_snapshot.features
        )
        assert sample.label_realized_at is not None
        assert sample.label_realized_at > sample.data_cutoff_at


def test_time_split_is_chronological_and_purges_overlapping_label_windows():
    dataset = build_direction_dataset(target(), observations(), qualification="formal")
    split = purged_time_split(dataset.samples)

    assert split.train[-1].as_of < split.validation[0].as_of < split.test[0].as_of
    assert all(item.label_realized_at < split.validation[0].as_of for item in split.train)
    assert all(item.label_realized_at < split.test[0].as_of for item in split.validation)
    assert split.purged_sample_ids


def test_baseline_pipeline_keeps_test_model_status_and_metric_denominators():
    dataset = build_direction_dataset(target(), observations(), qualification="development_test")
    split = purged_time_split(dataset.samples)
    artifact = train_majority_direction(
        split.train,
        target_key=target().target_key,
        dataset_version=dataset.dataset_version,
    )
    evaluation = evaluate_predictions(
        predict_baseline(artifact, split.test),
        target_key=target().target_key,
        model_version=artifact.model_version,
        dataset_version=dataset.dataset_version,
    )

    assert artifact.status == "test_only"
    assert evaluation.total_target_count == len(split.test)
    assert evaluation.metric_denominators["direction"] == len(split.test)
    assert evaluation.brier_score is None
    assert evaluation.mae is None
    assert evaluation.coverage_rate == 1.0


def test_evaluation_calculates_each_prediction_type_with_its_own_denominator():
    records = [
        PredictionRecord(
            sample_id="1",
            result_state="normal",
            actual_direction="up",
            predicted_direction="up",
            probability_up=0.8,
            actual_change=2,
            predicted_change=1,
            interval_lower=0,
            interval_upper=3,
        ),
        PredictionRecord(
            sample_id="2",
            result_state="normal",
            actual_direction="down",
            predicted_direction="up",
            probability_up=0.6,
        ),
        PredictionRecord(sample_id="3", result_state="insufficient_evidence"),
    ]

    result = evaluate_predictions(
        records,
        target_key=target().target_key,
        model_version="model-v1",
        dataset_version="dataset-v1",
    )

    assert result.direction_accuracy == 0.5
    assert result.majority_baseline == 0.5
    assert result.brier_score == 0.2
    assert result.mae == 1.0
    assert result.rmse == 1.0
    assert result.interval_coverage == 1.0
    assert result.coverage_rate == pytest.approx(2 / 3, abs=1e-8)
    assert result.metric_denominators == {
        "direction": 2,
        "probability": 2,
        "magnitude": 1,
        "interval": 1,
        "coverage": 3,
    }


def test_refusal_result_cannot_be_filled_with_fake_direction_or_probability():
    with pytest.raises(ValidationError):
        ForecastResult(
            forecast_version="f1",
            target=target(),
            result_state="insufficient_evidence",
            generated_at=datetime.now(UTC),
            data_cutoff_at=datetime.now(UTC),
            target_direction="flat",
            evidence_quality="insufficient",
            calibration_state="not_calibrated",
            environment="development_test",
            provenance="back_simulated",
        )


class FakeMarketService:
    def snapshot(self, asset_scope: str, *, selector: str, limit: int):
        points = [
            MarketObservation(
                observed_at=f"2026-01-{day:02d}",
                value=2 + day / 100,
                unit="percent",
            )
            for day in range(1, 31)
        ]
        instrument = MarketInstrument(
            instrument_id="UST_10Y",
            label="10Y",
            selector="10Y",
            metric="yield",
            unit="percent",
            series=points,
        )
        return MarketSnapshot(
            asset_scope=asset_scope,
            display_name="美债",
            default_instrument="UST_10Y",
            source={"code": "official", "name": "official"},
            timezone="America/New_York",
            calendar="US_BOND",
            quality=MarketQuality(status="partial", latest_observation="2026-01-30"),
            instruments=[instrument],
        )


def test_real_market_preview_remains_exploratory_when_available_at_is_missing():
    service = ForecastEngineeringService(market_service=FakeMarketService())
    result = service.dataset_preview(
        "us_treasury:UST_10Y:yield:5D:direction",
        limit=60,
    )

    assert result["result_state"] == "insufficient_evidence"
    assert result["dataset"]["qualification"] == "exploratory"
    assert "available_at" in "".join(result["dataset"]["limitations"])


def test_service_runs_complete_development_pipeline_without_calling_a_model_api():
    service = ForecastEngineeringService()
    result = service.run_development_test_pipeline(target().target_key, observations())

    assert result["model"].status == "test_only"
    assert result["evaluation"].total_target_count > 0


def test_blocked_futures_target_refuses_test_training_without_price_labels():
    service = ForecastEngineeringService()
    with pytest.raises(ValueError, match="会员持仓结构"):
        service.run_development_test_pipeline(
            "cn_treasury_futures:FUT_T:futures_price:1D:direction",
            observations(),
        )
