"""P3 actual SQL gates, isolated fixtures, no paid requests."""

from concurrent.futures import ThreadPoolExecutor

import pytest

pytest_plugins = ["tests.integration.factor_pipeline_fixtures"]

pytestmark = pytest.mark.integration


def test_atomic_publication_is_research_only_and_idempotent(p3_case):
    f = p3_case
    p = f.policy()
    before = f.repo.contexts(p)
    dry = f.runner().run(p)
    assert dry["writes"] == 0 and not f.calls
    result = f.runner().run(p, dry_run=False, idempotency_key=f.prefix)
    assert result["status"] == "completed" and len(f.calls) == 2
    with f.conn.cursor() as cur:
        cur.execute(
            "SELECT factor_id,research_eligible,validation_eligible,forecast_eligible,strategy_eligible FROM research_factor_application WHERE updated_by LIKE %s",
            ("p3-pipeline:%",),
        )
        rows = [
            r
            for r in cur.fetchall()
            if r[0]
            in [r["factor_id"] for r in result["items"][str(f.news_id)]["publication"]["records"]]
        ]
        assert len(rows) == 4 and all(r[1:] == (1, 0, 0, 0) for r in rows)
    assert f.repo.contexts(p) == before
    assert f.runner().run(p, dry_run=False, idempotency_key=f.prefix)["replayed"]
    other = f.runner().run(p, dry_run=False, idempotency_key=f.prefix + "other")
    assert other["skipped_news"] == 1 and len(f.calls) == 2


@pytest.mark.parametrize("outcome", ["rejected", "needs_evidence"])
def test_reviewer_can_stop_application_publication(p3_case, outcome):
    f = p3_case
    f.flags["outcome"] = outcome
    result = f.runner().run(f.policy(), dry_run=False, idempotency_key=f.prefix)
    publication = result["items"][str(f.news_id)]["publication"]
    assert publication["applications"] == 0
    with f.conn.cursor() as cur:
        cur.execute(
            "SELECT status FROM research_factor_definition WHERE standard_name=%s",
            (f.flags["raw_label"],),
        )
        assert cur.fetchone()[0] == "candidate"
        cur.execute(
            "SELECT DISTINCT review_status FROM research_factor_review_run WHERE extraction_id IN (SELECT id FROM research_factor_event WHERE event_id=%s)",
            (f.event_id,),
        )
        assert cur.fetchall() == ((outcome,),)


def test_partial_asset_failure_survives_approved_reviewer(p3_case):
    f = p3_case
    f.flags["include_failed"] = True
    with f.conn.cursor() as cur:
        cur.execute(
            "UPDATE research_event_impact SET analysis_state='analysis_failed',target_direction=NULL,market_effect=NULL,strength=NULL,confidence=NULL WHERE id=%s",
            (f.impact_ids[-1],),
        )
    result = f.runner().run(f.policy(), dry_run=False, idempotency_key=f.prefix)
    publication = result["items"][str(f.news_id)]["publication"]
    assert publication["applications"] == 3
    failed = next(r for r in publication["records"] if r["impact_id"] == f.impact_ids[-1])
    assert (
        failed["outcome"] == "approved"
        and not failed["checks"]["passed"]
        and failed["application_id"] is None
    )


@pytest.mark.parametrize("ambiguous", [False, True])
def test_exact_alias_matching_and_ambiguity(p3_case, ambiguous):
    f = p3_case
    seeded = []
    with f.conn.cursor() as cur:
        for n in range(2 if ambiguous else 1):
            cur.execute(
                "INSERT INTO research_factor_definition (stable_key,namespace,standard_name,category,status) VALUES (%s,'public',%s,'POLICY','active')",
                (f.prefix + str(n), f.prefix + "formal" + str(n)),
            )
            factor = cur.lastrowid
            seeded.append(factor)
            cur.execute(
                "INSERT INTO research_factor_alias (factor_id,alias_text,alias_normalized,mapping_basis,fact_state_scope) VALUES (%s,%s,%s,'unit','confirmed_arrangement')",
                (factor, f.flags["raw_label"], f.flags["raw_label"]),
            )
    result = f.runner().run(f.policy(), dry_run=False, idempotency_key=f.prefix)
    publication = result["items"][str(f.news_id)]["publication"]
    with f.conn.cursor() as cur:
        cur.execute(
            "SELECT COUNT(*) FROM research_factor_definition WHERE standard_name LIKE %s",
            (f.prefix + "%",),
        )
        assert cur.fetchone()[0] == len(seeded)
    if ambiguous:
        assert publication["applications"] == 0 and all(
            not r["checks"]["passed"] for r in publication["records"]
        )
    else:
        assert publication["applications"] == 4 and all(
            r["factor_id"] == seeded[0] for r in publication["records"]
        )


def test_approved_reviewer_cannot_publish_opposite_current_impacts(p3_case):
    f = p3_case
    with f.conn.cursor() as cur:
        cur.execute(
            """INSERT INTO research_event_impact
            (event_id,asset_scope,instrument_id,target_metric,target_direction,market_effect,analysis_state,horizon,strength,confidence,reason,transmission_path_json,decomposition_json,invalidations_json,evidence_ids_json,model_name,provider_model,prompt_version,data_cutoff_at,is_current)
            SELECT event_id,asset_scope,instrument_id,target_metric,'up','bearish',analysis_state,horizon,strength,confidence,reason,transmission_path_json,decomposition_json,invalidations_json,evidence_ids_json,model_name,provider_model,'unit-conflict',data_cutoff_at,1
            FROM research_event_impact WHERE id=%s""",
            (f.impact_ids[0],),
        )
    result = f.runner().run(f.policy(), dry_run=False, idempotency_key=f.prefix)
    pub = result["items"][str(f.news_id)]["publication"]
    assert pub["applications"] == 3
    blocked = next(r for r in pub["records"] if r["impact_id"] == f.impact_ids[0])
    assert not blocked["checks"]["passed"] and blocked["application_id"] is None


def test_snapshot_change_rolls_back_all_publication(p3_case):
    f = p3_case
    f.flags["invalidate"] = True
    result = f.runner().run(f.policy(), dry_run=False, idempotency_key=f.prefix)
    assert result["status"] == "paused" and len(f.calls) == 2
    with f.conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM research_factor_event WHERE event_id=%s", (f.event_id,))
        assert cur.fetchone()[0] == 0
        cur.execute(
            "SELECT COUNT(*) FROM research_factor_definition WHERE standard_name=%s",
            (f.flags["raw_label"],),
        )
        assert cur.fetchone()[0] == 0


def test_same_key_concurrency_does_not_repeat_extraction_or_review(p3_case):
    f = p3_case
    f.flags["block"] = True
    p = f.policy()
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(f.runner().run, p, dry_run=False, idempotency_key=f.prefix)
        assert f.entered.wait(15)
        try:
            other = f.runner().run(p, dry_run=False, idempotency_key=f.prefix)
            assert other["status"] == "paused" and len(f.calls) == 1
        finally:
            f.release.set()
        result = first.result(timeout=25)
    assert result["status"] == "completed" and len(f.calls) == 2


def test_manual_updates_preserve_proof_and_cannot_restore_revoked_qualification(p3_case):
    from backend.repositories.research_factor_repository import (
        ResearchFactorConflict,
        ResearchFactorRepository,
    )

    f = p3_case
    result = f.runner().run(f.policy(), dry_run=False, idempotency_key=f.prefix)
    factor_id = result["items"][str(f.news_id)]["publication"]["records"][0]["factor_id"]
    repo = ResearchFactorRepository()
    payload = {
        "asset_scope": "ust",
        "instrument_id": "5Y",
        "target_metric": "yield",
        "horizon": "short",
        "application_status": "eligible",
        "research_eligible": True,
        "updated_by": "untrusted-admin-name",
    }
    updated = repo.upsert_application(factor_id, payload)
    assert updated["updated_by"].startswith("p3-pipeline:") and updated["research_eligible"]
    revoked = repo.upsert_application(factor_id, {**payload, "research_eligible": False})
    assert not revoked["research_eligible"]
    with pytest.raises(ResearchFactorConflict):
        repo.upsert_application(factor_id, payload)
