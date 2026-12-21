"""P5 isolated test-only receipts, complete refusal matrix and atomic publication."""

import json
from concurrent.futures import ThreadPoolExecutor

import pymysql
import pytest

from backend.repositories.analysis_batch_repository import BatchBusy
from backend.repositories.forecast_admission_repository import ForecastAdmissionRepository
from tests.integration.test_event_study_db import p4_case as p4_case

pytest_plugins = ["tests.integration.factor_pipeline_fixtures"]
pytestmark = pytest.mark.integration


@pytest.fixture
def p5_case(p4_case, request):
    f = p4_case

    def cleanup():
        with f.conn.cursor() as cur:
            cur.execute(
                "SELECT id,result_json FROM task_runs WHERE task_name='forecast_admission' AND JSON_CONTAINS(JSON_EXTRACT(payload_json,'$.p4_plan.application_ids'),%s)",
                (json.dumps(f.p4_plan.application_ids[0]),),
            )
            for run_id, raw in cur.fetchall():
                versions = json.loads(raw)["versions"]
                for table, column, values in [
                    (
                        "research_forecast_run",
                        "forecast_version",
                        [r["forecast_version"] for r in versions],
                    ),
                    (
                        "research_forecast_model",
                        "model_version",
                        [r["model_version"] for r in versions if r["model_version"]],
                    ),
                    (
                        "research_forecast_dataset",
                        "dataset_version",
                        [r["dataset_version"] for r in versions],
                    ),
                ]:
                    if values:
                        cur.execute(
                            "DELETE FROM "
                            + table
                            + " WHERE "
                            + column
                            + " IN ("
                            + ",".join(["%s"] * len(values))
                            + ")",
                            tuple(values),
                        )
                cur.execute("DELETE FROM task_runs WHERE id=%s", (run_id,))
        f.conn.commit()

    request.addfinalizer(cleanup)
    f.p4_repo.run(f.p4_plan, execute=True)
    f.p5_repo = ForecastAdmissionRepository()
    return f


def test_matrix_refusals_are_atomic_queryable_idempotent_and_never_train(p5_case):
    f = p5_case
    dry = f.p5_repo.run(f.p4_plan)
    assert dry["writes"] == 0 and dry["target_count"] == 240 and dry["trained_models"] == 0
    with ThreadPoolExecutor(max_workers=2) as pool:

        def go(_):
            try:
                return f.p5_repo.run(f.p4_plan, execute=True)
            except BatchBusy:
                return {"busy": True}

        results = list(pool.map(go, range(2)))
    assert sum(r.get("writes", 0) for r in results) == 481
    replay = f.p5_repo.run(f.p4_plan, execute=True)
    assert replay["replayed"] and replay["writes"] == 0
    assert f.p5_repo.run(f.p4_plan)["dry_run"] is True
    versions = [r["forecast_version"] for r in replay["versions"]]
    with f.conn.cursor() as cur:
        cur.execute(
            "SELECT result_state,COUNT(*) FROM research_forecast_run WHERE forecast_version IN ("
            + ",".join(["%s"] * len(versions))
            + ") GROUP BY result_state",
            tuple(versions),
        )
        assert dict(cur.fetchall()) == {"insufficient_samples": 96, "target_not_enabled": 144}
        cur.execute(
            "SELECT COUNT(*) FROM research_forecast_run WHERE forecast_version IN ("
            + ",".join(["%s"] * len(versions))
            + ") AND (target_direction IS NOT NULL OR probability_json IS NOT NULL OR expected_move IS NOT NULL OR prediction_interval_json IS NOT NULL OR model_version IS NOT NULL)",
            tuple(versions),
        )
        assert cur.fetchone()[0] == 0
    assert len(f.calls) == 2  # Only the P3 fixture's two mocked calls, never a live request.


def test_requires_a_persisted_p4_version(p4_case):
    with pytest.raises(ValueError, match="已持久化"):
        ForecastAdmissionRepository().run(p4_case.p4_plan, execute=True)


def test_changed_source_cannot_reuse_p4_or_publish(p5_case):
    f = p5_case
    with f.conn.cursor() as cur:
        cur.execute(
            "UPDATE research_event_impact SET reason='t10 owned fixture changed' WHERE id=%s",
            (f.impact_ids[0],),
        )
    with pytest.raises(ValueError):
        f.p5_repo.run(f.p4_plan, execute=True)


def test_version_collision_rolls_back_prior_rows(p5_case, request):
    f = p5_case
    dry = f.p5_repo.run(f.p4_plan)
    owned = dry["versions"][1]["dataset_version"]

    def cleanup_collision():
        with f.conn.cursor() as cur:
            cur.execute("DELETE FROM research_forecast_dataset WHERE dataset_version=%s", (owned,))
        f.conn.commit()

    request.addfinalizer(cleanup_collision)
    with f.conn.cursor() as cur:
        cur.execute(
            "INSERT INTO research_forecast_dataset (dataset_version,target_key,qualification,builder_version,config_json,limitations_json) VALUES (%s,'t10-collision-fixture','ineligible','fixture','{}','[]')",
            (owned,),
        )
    with pytest.raises(pymysql.err.IntegrityError):
        f.p5_repo.run(f.p4_plan, execute=True)
    first = dry["versions"][0]
    with f.conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM research_forecast_dataset WHERE dataset_version=%s",
            (first["dataset_version"],),
        )
        assert cur.fetchone()[0] == 0
        cur.execute(
            "SELECT COUNT(*) FROM research_forecast_run WHERE forecast_version=%s",
            (first["forecast_version"],),
        )
        assert cur.fetchone()[0] == 0
