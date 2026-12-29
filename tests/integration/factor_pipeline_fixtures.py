"""Explicitly labelled, individually cleaned P2/P3 fixtures; never truncate shared tables."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import uuid
from types import SimpleNamespace

import pymysql
import pytest

from backend.common.llm_budget import current_budget
from backend.factor.pipeline import FactorPipelinePolicy, FactorPipelineRunner
from backend.factor.pipeline_contracts import snapshot_hash
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository


def cleanup_prefix(conn, prefix):
    assert re.fullmatch(r"t08-[0-9a-f]{32}", prefix)
    with conn.cursor(pymysql.cursors.Cursor) as cur:
        cur.execute("SELECT DATABASE()")
        assert cur.fetchone()[0].endswith("_test")
        cur.execute(
            "SELECT id FROM news WHERE source='t08-contract-fixture' AND title LIKE %s", (prefix + "%",)
        )
        news = [r[0] for r in cur.fetchall()]
        owned_runs = []
        for n in news:
            for task_type, table in (("event_analysis", "research_event_analysis_task"),
                                     ("factor_analysis", "research_factor_analysis_task"),
                                     ("event_synthesis", "research_event_synthesis_task")):
                cur.execute("SELECT id FROM " + table + " WHERE news_id=%s", (n,))
                for (task_id,) in list(cur.fetchall()):
                    cur.execute("SELECT id FROM task_runs WHERE task_name=%s", (f"{task_type}:{task_id}",))
                    owned_runs.extend(r[0] for r in cur.fetchall())
                    cur.execute("DELETE FROM llm_usage_log WHERE request_id LIKE %s",
                                (f"task:{task_type}:{task_id}:run:%",))
            cur.execute("SELECT id FROM task_runs WHERE task_name='news_importance_scoring' "
                        "AND JSON_EXTRACT(payload_json,'$.news_id')=%s", (n,))
            owned_runs.extend(r[0] for r in cur.fetchall())
        cur.execute("SELECT id FROM task_runs WHERE idempotency_key LIKE %s", ("p2-trigger:" + prefix + "%",))
        owned_runs.extend(r[0] for r in cur.fetchall())
        cur.execute("SELECT id FROM research_public_event WHERE canonical_title=%s", (prefix,))
        events = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT id FROM research_event_family WHERE title=%s", (prefix,))
        families = [r[0] for r in cur.fetchall()]
        cur.execute(
            "SELECT id FROM research_evidence_item WHERE source_name='t08-contract-fixture' AND title=%s",
            (prefix,),
        )
        evidence = [r[0] for r in cur.fetchall()]
        cur.execute(
            "SELECT id FROM research_factor_definition WHERE standard_name LIKE %s OR stable_key LIKE %s",
            (prefix + "%", prefix + "%"),
        )
        factors = [r[0] for r in cur.fetchall()]
        for factor in factors:
            for table in [
                "research_signal_evaluation",
                "research_factor_application",
                "research_factor_lifecycle_event",
                "research_factor_review_run",
                "research_factor_event",
                "research_factor_alias",
            ]:
                cur.execute("DELETE FROM " + table + " WHERE factor_id=%s", (factor,))
            cur.execute("DELETE FROM research_factor_definition WHERE id=%s", (factor,))
        cur.execute(
            "SELECT id FROM task_runs WHERE idempotency_key LIKE %s", ("p3-batch:" + prefix + "%",)
        )
        runs = owned_runs + [r[0] for r in cur.fetchall()]
        for event in events:
            cur.execute(
                "SELECT id FROM task_runs WHERE task_name='factor_event_publication' AND JSON_EXTRACT(result_json,'$.event_id')=%s",
                (event,),
            )
            runs.extend(r[0] for r in cur.fetchall())
        for run in runs:
            cur.execute("DELETE FROM task_events WHERE task_run_id=%s", (run,))
            cur.execute("DELETE FROM task_runs WHERE id=%s", (run,))
        for n in news:
            cur.execute("DELETE FROM research_event_synthesis_task WHERE news_id=%s", (n,))
            cur.execute("DELETE FROM research_factor_analysis_task WHERE news_id=%s", (n,))
            cur.execute("DELETE FROM research_event_analysis_task WHERE news_id=%s", (n,))
        for event in events:
            cur.execute("DELETE FROM research_event_impact WHERE event_id=%s", (event,))
            cur.execute("DELETE FROM research_event_evidence_link WHERE event_id=%s", (event,))
            cur.execute("DELETE FROM research_public_event WHERE id=%s", (event,))
        for e in evidence:
            cur.execute("DELETE FROM research_evidence_item WHERE id=%s", (e,))
        for family in families:
            cur.execute("DELETE FROM research_event_family WHERE id=%s", (family,))
        for n in news:
            cur.execute("DELETE FROM news_content_blocks WHERE news_id=%s", (n,))
            cur.execute("DELETE FROM news WHERE id=%s", (n,))
    conn.commit()


@pytest.fixture
def p3_case(mysql_conn, test_db_name, monkeypatch, request):
    assert test_db_name.endswith("_test")
    prefix = "t08-" + uuid.uuid4().hex
    request.addfinalizer(lambda: cleanup_prefix(mysql_conn, prefix))
    body = prefix + " explicit P2/P3 contract fixture; not real financial evidence"
    with mysql_conn.cursor() as cur:
        cur.execute("SELECT DATABASE(),@@server_uuid")
        database, server = cur.fetchone()
        assert database == test_db_name
        cur.execute(
            "INSERT INTO news (source,title,content,pub_time,url,global_uid) VALUES ('t08-contract-fixture',%s,%s,'2026-12-10 10:00:00',%s,%s)",
            (prefix, body, "https://unit.invalid/" + prefix, uuid.uuid4().hex),
        )
        news_id = cur.lastrowid
        cur.execute(
            "INSERT INTO research_event_family (canonical_key,title) VALUES (%s,%s)",
            (hashlib.sha256((prefix + "family").encode()).hexdigest(), prefix),
        )
        family_id = cur.lastrowid
        cur.execute(
            """INSERT INTO research_public_event (family_id,canonical_key,canonical_title,event_type,fact_state,summary,event_time,published_at,available_at,dedup_version)
            VALUES (%s,%s,%s,'policy','confirmed_arrangement',%s,'2026-12-10 10:00:00','2026-12-10 10:00:00','2026-12-10 10:00:00','unit-p2')""",
            (family_id, hashlib.sha256(prefix.encode()).hexdigest(), prefix, body),
        )
        event_id = cur.lastrowid
        cur.execute(
            """INSERT INTO research_evidence_item (evidence_type,source_table,source_id,source_version,content_hash,source_name,title,excerpt,published_at,available_at,authorization_scope,content_nature)
            VALUES ('news','news',%s,%s,%s,'t08-contract-fixture',%s,%s,'2026-12-10 10:00:00','2026-12-10 10:00:00','public','reported_material')""",
            (
                str(news_id),
                prefix[:32],
                hashlib.sha256((prefix + "\n" + body).encode()).hexdigest(),
                prefix,
                body,
            ),
        )
        evidence_id = cur.lastrowid
        cur.execute(
            "INSERT INTO research_event_evidence_link (event_id,evidence_id,relationship) VALUES (%s,%s,'supports')",
            (event_id, evidence_id),
        )
        impact_ids = []
        for asset in ["cgb", "credit", "futures", "ust"]:
            cur.execute(
                """INSERT INTO research_event_impact
                (event_id,asset_scope,instrument_id,target_metric,target_direction,market_effect,analysis_state,horizon,strength,confidence,reason,transmission_path_json,decomposition_json,invalidations_json,evidence_ids_json,model_name,provider_model,prompt_version,data_cutoff_at,is_current)
                VALUES (%s,%s,%s,%s,%s,'bullish','impact_identified','short',0.6,0.7,%s,'[]','{}','[]',%s,'deepseek','unit-provider','unit-p2','2026-12-15 01:53:38.751249',1)""",
                (
                    event_id,
                    asset,
                    "5Y" if asset == "ust" else "ALL",
                    "futures_price"
                    if asset == "futures"
                    else "credit_spread"
                    if asset == "credit"
                    else "yield",
                    "up" if asset == "futures" else "down",
                    body,
                    json.dumps([evidence_id]),
                ),
            )
            impact_ids.append(cur.lastrowid)
        cur.execute(
            """INSERT INTO research_event_analysis_task (news_id,event_id,owner_username,status,requested_model,prompt_version)
            VALUES (%s,%s,'unit','completed','deepseek','unit-p2')""",
            (news_id, event_id),
        )
    repo = FactorPipelineRepository()
    calls = []
    flags = {
        "outcome": "approved",
        "block": False,
        "raw_label": prefix + "政策驱动",
        "include_failed": False,
        "invalidate": False,
    }
    entered, release = threading.Event(), threading.Event()
    monkeypatch.setattr(
        "backend.factor.pipeline.get_analysis_model_info",
        lambda _: {"provider_model": "deepseek-v4.1-flash-1017"},
    )

    def forbidden(*args, **kwargs):
        raise AssertionError("DB test cannot call any external model")

    monkeypatch.setattr("backend.common.llm_call.get_llm_client", forbidden)
    monkeypatch.setattr("backend.common.llm_call.get_async_llm_client", forbidden)

    def policy():
        base = SimpleNamespace(
            news_ids=(news_id,),
            start_time="2026-09-14 00:00:00",
            end_time="2026-12-15 09:53:38.751249",
        )
        c = repo.contexts(base)[0]
        return FactorPipelinePolicy(
            model_name="deepseek",
            news_ids=(news_id,),
            context_hashes=((news_id, snapshot_hash(c)),),
            limit=1,
            batch_size=1,
            end_time=base.end_time,
            validation_cutoff_at="2026-12-15T01:53:38.751249Z",
            expected_server_uuid=server,
            approved_plan_sha256=hashlib.sha256(prefix.encode()).hexdigest(),
            max_requests=2,
            max_cost_cny="0.50",
            input_cny_per_million="2",
            output_cny_per_million="8",
            pricing_reference="unit fixture tariff",
        )

    def caller(messages, **kwargs):
        guard = current_budget.get()
        assert guard is not None
        guard.before_request(
            {"model": kwargs["provider_model"], "messages": messages, "max_tokens": 2000}
        )
        calls.append(kwargs["call_source"])
        if flags["block"] and len(calls) == 1:
            entered.set()
            assert release.wait(25)
        guard.after_request(
            SimpleNamespace(
                id="unit", usage=SimpleNamespace(prompt_tokens=100, completion_tokens=100)
            )
        )
        data = json.loads(messages[1]["content"])
        if kwargs["call_source"] == "factor_extract":
            applications = []
            for i in data["impacts"][:4]:
                if i["analysis_state"] != "impact_identified" and not flags["include_failed"]:
                    continue
                applications.append(
                    {
                        "impact_id": i["id"],
                        "asset_scope": i["asset_scope"],
                        "instrument_id": i["instrument_id"],
                        "target_metric": i["target_metric"],
                        "horizon": i["horizon"],
                        "target_direction": i["target_direction"] or "down",
                        "evidence_ids": [evidence_id],
                    }
                )
            return json.dumps(
                {
                    "factors": [
                        {
                            "key": "F1",
                            "raw_factor_label": flags["raw_label"],
                            "namespace": "public",
                            "category": "POLICY",
                            "applications": applications,
                        }
                    ]
                }
            )
        if flags["invalidate"]:
            with mysql_conn.cursor() as cur:
                cur.execute(
                    "UPDATE research_event_impact SET is_current=0 WHERE id=%s", (impact_ids[0],)
                )
        return json.dumps(
            {
                "reviews": [
                    {
                        "candidate_key": f["key"],
                        "impact_id": a["impact_id"],
                        "outcome": flags["outcome"],
                        "reason": "independent labelled test review",
                        "evidence_ids": [evidence_id],
                    }
                    for f in data["proposals"]
                    for a in f["applications"]
                ]
            }
        )

    case = SimpleNamespace(
        repo=repo,
        conn=mysql_conn,
        prefix=prefix,
        news_id=news_id,
        event_id=event_id,
        evidence_id=evidence_id,
        impact_ids=impact_ids,
        policy=policy,
        calls=calls,
        flags=flags,
        entered=entered,
        release=release,
        runner=lambda: FactorPipelineRunner(repo, caller),
    )
    yield case
