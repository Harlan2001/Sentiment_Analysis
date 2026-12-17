"""P4 server receipts, immutable results and rollback on explicitly verified *_test."""

import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.repositories.analysis_batch_repository import BatchBusy
from backend.repositories.event_study_repository import EventStudyRepository, StudyPlan
from tests.unit.research.test_event_study import calendar

pytest_plugins = ["tests.integration.factor_pipeline_fixtures"]
pytestmark = pytest.mark.integration


@pytest.fixture
def p4_case(p3_case, request):
    f = p3_case
    result = f.runner().run(f.policy(), dry_run=False, idempotency_key=f.prefix)
    records = result["items"][str(f.news_id)]["publication"]["records"]
    ids = [r["application_id"] for r in records]
    key = "market-snapshot:" + f.prefix

    def cleanup():
        with f.conn.cursor() as cur:
            cur.execute(
                "DELETE FROM task_runs WHERE idempotency_key=%s OR (task_name='point_in_time_event_study' AND JSON_CONTAINS(JSON_EXTRACT(payload_json,'$.plan.application_ids'),%s))",
                (key, json.dumps(ids[0])),
            )
        f.conn.commit()

    request.addfinalizer(cleanup)
    snapshot = {"validation_cutoff_at": "2026-12-15T01:53:38.751249Z", "records": []}
    with f.conn.cursor() as cur:
        cur.execute(
            "INSERT INTO task_runs (task_name,task_type,idempotency_key,status,result_json) VALUES ('market_validation_snapshot','t09-labelled-fixture',%s,'completed',%s)",
            (key, json.dumps(snapshot)),
        )
    policy = f.policy()
    plan = StudyPlan(
        application_ids=ids,
        validation_cutoff_at=policy.validation_cutoff_at,
        expected_server_uuid=policy.expected_server_uuid,
        snapshot_key=f.prefix,
        calendars={a: calendar(asset_scope=a) for a in ["cgb", "credit", "futures", "ust"]},
    )
    f.p4_repo = EventStudyRepository()
    f.p4_plan = plan
    f.p4_records = records
    return f


def test_dry_run_read_only_publication_is_idempotent_and_never_qualifies(p4_case):
    f = p4_case
    dry = f.p4_repo.run(f.p4_plan)
    assert dry["writes"] == 0 and dry["unique_source_events"] == 1 and len(f.calls) == 2
    result = f.p4_repo.run(f.p4_plan, execute=True)
    assert result["writes"] == 5 and all(
        a["eligibility_state"] == "insufficient_samples" for a in result["applications"]
    )
    assert f.p4_repo.run(f.p4_plan, execute=True)["replayed"]
    with f.conn.cursor() as cur:
        cur.execute(
            "SELECT sample_count,avg_move,hit_rate,majority_base,volatility,metadata_json FROM research_signal_evaluation WHERE factor_id=%s",
            (f.p4_records[0]["factor_id"],),
        )
        rows = cur.fetchall()
        assert len(rows) == 4 and all(r[:5] == (0, None, None, None, None) for r in rows)
        assert all(len(json.loads(r[5])["windows"]) == 4 for r in rows)
        cur.execute(
            "SELECT research_eligible,validation_eligible,forecast_eligible,strategy_eligible FROM research_factor_application WHERE factor_id=%s",
            (f.p4_records[0]["factor_id"],),
        )
        assert all(r == (1, 0, 0, 0) for r in cur.fetchall())
    assert result["llm_requests"] == result["tokens"] == 0 and result["cost_cny"] == "0"


@pytest.mark.parametrize(
    "failure",
    [
        "app_revoked",
        "review_rejected",
        "program_failed",
        "p2_changed",
        "extraction_changed",
        "old_news",
        "missing_snapshot",
        "wrong_server",
    ],
)
def test_source_authorization_failures_write_nothing(p4_case, failure):
    f = p4_case
    record = f.p4_records[0]
    with f.conn.cursor() as cur:
        if failure == "app_revoked":
            cur.execute(
                "UPDATE research_factor_application SET research_eligible=0 WHERE id=%s",
                (record["application_id"],),
            )
        elif failure == "review_rejected":
            cur.execute(
                "UPDATE research_factor_review_run SET review_status='rejected' WHERE id=%s",
                (record["review_id"],),
            )
        elif failure == "program_failed":
            cur.execute(
                "UPDATE research_factor_review_run SET program_checks_json='{}' WHERE id=%s",
                (record["review_id"],),
            )
        elif failure == "p2_changed":
            cur.execute(
                "UPDATE research_event_impact SET reason='changed' WHERE id=%s",
                (record["impact_id"],),
            )
        elif failure == "extraction_changed":
            cur.execute(
                "UPDATE research_factor_event SET target_direction='up' WHERE id=%s",
                (record["extraction_id"],),
            )
        elif failure == "old_news":
            cur.execute("UPDATE news SET pub_time='2026-09-13 23:59:59' WHERE id=%s", (f.news_id,))
    plan = f.p4_plan
    if failure == "missing_snapshot":
        plan = plan.model_copy(update={"snapshot_key": "missing-fixture"})
    if failure == "wrong_server":
        plan = plan.model_copy(update={"expected_server_uuid": "wrong-fixture"})
    with pytest.raises(ValueError):
        f.p4_repo.run(plan, execute=True)
    with f.conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM research_signal_evaluation WHERE factor_id=%s",
            (record["factor_id"],),
        )
        assert cur.fetchone()[0] == 0


def test_concurrent_replay_and_atomic_collision_rollback(p4_case):
    f = p4_case

    def go():
        try:
            return f.p4_repo.run(f.p4_plan, execute=True)
        except BatchBusy:
            return {"busy": True}

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: go(), range(2)))
    assert sum(r.get("writes", 0) for r in results) == 5
    original = f.p4_repo.run(f.p4_plan, execute=True)
    plan = f.p4_plan.model_copy(
        update={
            "calendars": {
                k: v.model_copy(update={"source_version": "new-fixture-version"})
                for k, v in f.p4_plan.calendars.items()
            }
        }
    )
    with pytest.raises(ValueError, match="绑定其他输入"):
        f.p4_repo.run(plan, execute=True)
    assert f.p4_repo.run(f.p4_plan, execute=True)["fingerprint"] == original["fingerprint"]


def test_non_test_database_refused_before_any_business_query():
    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, *args):
            pass

        def fetchone(self):
            return {"db": "Sentiment_analysis"}

    class Connection:
        def cursor(self):
            return Cursor()

    with pytest.raises(ValueError, match="_test"):
        EventStudyRepository().inputs(Connection(), None)
