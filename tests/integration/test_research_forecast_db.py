"""P5真实测试库：测试数据集、测试模型、预测版本和评价隔离持久化。"""

from datetime import datetime, timezone

import pytest

from backend.repositories.research_forecast_repository import ResearchForecastRepository

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clean(clean_tables):
    clean_tables(
        "research_forecast_evaluation",
        "research_forecast_run",
        "research_forecast_model",
        "research_forecast_dataset",
    )


def test_p5_test_artifacts_are_versioned_and_queryable_without_becoming_formal():
    repository = ResearchForecastRepository.from_environment()
    now = datetime(2026, 12, 2, 8, tzinfo=timezone.utc)
    target_key = "us_treasury:UST_10Y:yield:5D:direction"

    dataset_id = repository.save_dataset(
        {
            "dataset_version": "dataset:test:ust10y",
            "target_key": target_key,
            "qualification": "development_test",
            "builder_version": "p5-direction-dataset-v1",
            "data_cutoff_at": now,
            "sample_count": 40,
            "excluded_count": 5,
            "config": {"horizon": "5D"},
            "limitations": ["测试数据"],
        }
    )
    model_id = repository.save_model(
        {
            "model_version": "baseline:test:ust10y",
            "target_key": target_key,
            "dataset_version": "dataset:test:ust10y",
            "model_type": "majority_direction",
            "environment": "development_test",
            "status": "test_only",
            "config": {},
            "metrics": {"direction_accuracy": 0.5},
            "trained_at": now,
        }
    )
    run_id = repository.save_run(
        {
            "forecast_version": "forecast:test:ust10y",
            "target_key": target_key,
            "asset_scope": "us_treasury",
            "instrument_id": "UST_10Y",
            "target_metric": "yield",
            "forecast_horizon": "5D",
            "forecast_type": "direction",
            "result_state": "normal",
            "target_direction": "up",
            "generated_at": now,
            "data_cutoff_at": now,
            "feature_snapshot_id": "feature:test:ust10y",
            "dataset_version": "dataset:test:ust10y",
            "model_version": "baseline:test:ust10y",
            "environment": "development_test",
            "provenance": "back_simulated",
            "evidence": [],
            "limitations": ["测试结果，不进入正式页面"],
        }
    )
    evaluation_id = repository.save_evaluation(
        {
            "evaluation_version": "evaluation:test:ust10y",
            "target_key": target_key,
            "model_version": "baseline:test:ust10y",
            "dataset_version": "dataset:test:ust10y",
            "environment": "development_test",
            "provenance": "back_simulated",
            "total_target_count": 10,
            "evaluated_count": 10,
            "refusal_count": 0,
            "metrics": {"direction_accuracy": 0.5},
            "denominators": {"direction": 10},
            "limitations": ["测试评价"],
            "evaluated_at": now,
        }
    )

    rows, schema_available = repository.list_runs(target_key=target_key)

    assert dataset_id > 0 and model_id > 0 and run_id > 0 and evaluation_id > 0
    assert schema_available is True
    assert len(rows) == 1
    assert rows[0]["environment"] == "development_test"
    assert rows[0]["provenance"] == "back_simulated"
    assert rows[0]["limitations_json"] == ["测试结果，不进入正式页面"]
