"""Atomic dual-gate P3 publication on the existing 94-table schema, test-only batch."""

from __future__ import annotations

import hashlib
import json

from backend.common.llm_budget import BatchStopped
from backend.factor.pipeline_contracts import (
    PIPELINE_VERSION,
    REVIEW_VERSION,
    duplicate_proposals,
    program_checks,
    review_index,
    review_input,
    snapshot_hash,
)
from backend.factor.research_factor import match_standard_factor, normalize_label
from backend.repositories.analysis_batch_repository import AnalysisBatchRepository, decode
from backend.repositories.base import ExecutionLeaseError, serialize_row
from backend.repositories.event_batch_repository import EventBatchRepository


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)


class FactorPipelineRepository(AnalysisBatchRepository):
    task_name = "factor_pipeline_batch"
    key_prefix = "p3-batch:"
    verify_target = EventBatchRepository.verify_target
    require_original_paid_ledger = EventBatchRepository.require_original_paid_ledger

    def contexts(self, policy, *, conn=None, news_ids=None, lock=False):
        if conn is None:
            with self._connection() as borrowed:
                self.require_test(borrowed)
                return self.contexts(policy, conn=borrowed, news_ids=news_ids, lock=lock)
        ids = news_ids or policy.news_ids
        slots = ",".join(["%s"] * len(ids))
        suffix = " FOR UPDATE" if lock else ""
        with conn.cursor() as cur:
            cur.execute(
                f"""SELECT n.id AS news_id,n.pub_time,t.event_id,t.requested_model
                FROM news n JOIN research_event_analysis_task t ON t.news_id=n.id
                WHERE n.id IN ({slots}) AND n.pub_time>=%s AND n.pub_time<=%s
                AND t.status='completed' AND t.event_id IS NOT NULL
                ORDER BY n.pub_time DESC,n.id DESC{suffix}""",
                (*ids, policy.start_time, policy.end_time),
            )
            sources = cur.fetchall()
            contexts = []
            for source in sources:
                cur.execute(
                    "SELECT id,canonical_title,event_type,fact_state,summary,event_time,published_at,available_at,dedup_version FROM research_public_event WHERE id=%s"
                    + suffix,
                    (source["event_id"],),
                )
                event = serialize_row(cur.fetchone())
                cur.execute(
                    """SELECT e.id,e.source_table,e.source_id,e.source_version,e.content_hash,e.title,e.excerpt,e.available_at,e.authorization_scope
                    FROM research_evidence_item e JOIN research_event_evidence_link l ON l.evidence_id=e.id
                    WHERE l.event_id=%s ORDER BY e.id"""
                    + suffix,
                    (source["event_id"],),
                )
                evidence = [serialize_row(r) for r in cur.fetchall()]
                cur.execute(
                    """SELECT id,event_id,asset_scope,instrument_id,target_metric,target_direction,market_effect,
                    analysis_state,horizon,strength,confidence,reason,transmission_path_json,decomposition_json,
                    invalidations_json,evidence_ids_json,model_name,provider_model,prompt_version,data_cutoff_at,is_current
                    FROM research_event_impact WHERE event_id=%s AND is_current=1 AND model_name=%s ORDER BY id"""
                    + suffix,
                    (source["event_id"], source["requested_model"]),
                )
                impacts = []
                for row in cur.fetchall():
                    item = serialize_row(row)
                    for field in [
                        "transmission_path",
                        "decomposition",
                        "invalidations",
                        "evidence_ids",
                    ]:
                        item[field] = item.pop(field + "_json")
                    impacts.append(item)
                contexts.append(
                    {
                        "news_id": source["news_id"],
                        "pub_time": str(source["pub_time"]),
                        "event": event,
                        "evidence": evidence,
                        "impacts": impacts,
                    }
                )
        return contexts

    @staticmethod
    def marker(context, policy):
        return (
            "p3-event:"
            + hashlib.sha256(
                encoded(
                    [
                        snapshot_hash(context),
                        policy.pipeline_version,
                        policy.prompt_sha256,
                        policy.provider_model,
                        policy.reviewer_provider_model,
                    ]
                ).encode()
            ).hexdigest()
        )

    def cached(self, context, policy):
        with self._connection() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT result_json FROM task_runs WHERE task_name='factor_event_publication' AND idempotency_key=%s AND status='completed'",
                (self.marker(context, policy),),
            )
            row = cur.fetchone()
            return decode(row["result_json"]) if row else None

    @staticmethod
    def catalog(conn):
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id,stable_key,namespace,standard_name,category,status,version FROM research_factor_definition WHERE status='active' AND valid_to IS NULL ORDER BY id"
            )
            definitions = [serialize_row(r) for r in cur.fetchall()]
            cur.execute(
                "SELECT factor_id,alias_text,fact_state_scope,alias_type,valid_to FROM research_factor_alias WHERE alias_type='approved' AND valid_to IS NULL ORDER BY id"
            )
            aliases = cur.fetchall()
        for definition in definitions:
            definition["aliases"] = [r for r in aliases if r["factor_id"] == definition["id"]]
        return definitions

    def publish(self, context, extraction, review, policy, session):
        # One catalog lock serializes definition matching and application creation, not model calls.
        with self.locked("p3-catalog-publication") as (conn, _):
            with session.connection.cursor() as owner:
                owner.execute("SELECT CONNECTION_ID() AS id")
                owner_id = owner.fetchone()["id"]
            session.connection.commit()
            with conn.cursor() as cur:
                cur.execute("SELECT IS_USED_LOCK(%s)=%s AS owned", (session.lock, owner_id))
                if not cur.fetchone()["owned"]:
                    raise ExecutionLeaseError("P3 执行器已丢失连接锁")
                cur.execute(
                    "SELECT payload_json,status,UNIX_TIMESTAMP() AS epoch FROM task_runs WHERE id=%s FOR UPDATE",
                    (session.run_id,),
                )
                job = cur.fetchone()
                payload = decode(job["payload_json"])
                lease = payload.get("_batch_lease", {})
                if (
                    job["status"] != "running"
                    or lease.get("token") != session.token
                    or lease.get("expires_at", 0) <= job["epoch"]
                ):
                    raise ExecutionLeaseError("P3 发布租约失效")
                if payload.get("stop_requested"):
                    raise BatchStopped("P3 已请求人工停止")
                current = self.contexts(
                    policy, conn=conn, news_ids=(context["news_id"],), lock=True
                )
                if len(current) != 1 or snapshot_hash(current[0]) != snapshot_hash(context):
                    raise ValueError("P2 current 事件/证据/影响已变化，禁止发布旧快照")
                marker = self.marker(context, policy)
                cur.execute("SELECT result_json FROM task_runs WHERE idempotency_key=%s", (marker,))
                old = cur.fetchone()
                if old:
                    conn.rollback()
                    return {**decode(old["result_json"]), "replayed": True}
                index = review_index(extraction, review)
                catalog = self.catalog(conn)
                mappings = {}
                for factor in extraction.factors:
                    matches = [
                        match_standard_factor(
                            factor.raw_factor_label,
                            fact_state=context["event"]["fact_state"],
                            asset_scope=app.asset_scope,
                            definitions=catalog,
                        )
                        for app in factor.applications
                    ]
                    matched = {m.factor_id for m in matches if m.state == "matched"}
                    if any(m.state == "ambiguous" for m in matches) or len(matched) > 1:
                        mappings[factor.key] = None
                    elif matched:
                        chosen = next(m for m in matches if m.factor_id is not None)
                        mappings[factor.key] = (chosen.factor_id, chosen.mapping_basis)
                    else:
                        stable = (
                            "candidate."
                            + hashlib.sha256(
                                encoded(
                                    [
                                        factor.namespace,
                                        context["event"]["fact_state"],
                                        normalize_label(factor.raw_factor_label),
                                    ]
                                ).encode()
                            ).hexdigest()[:40]
                        )
                        cur.execute(
                            """INSERT INTO research_factor_definition (stable_key,namespace,standard_name,category,factor_type,description,status)
                            VALUES (%s,%s,%s,%s,'conceptual','P3 event-level extraction; pending independent review','candidate')
                            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                            (stable, factor.namespace, factor.raw_factor_label, factor.category),
                        )
                        mappings[factor.key] = (int(cur.lastrowid), "no_reliable_exact_match")
                duplicates = duplicate_proposals(extraction)
                mapped_keys = {}
                for factor in extraction.factors:
                    mapping = mappings[factor.key]
                    for app in factor.applications:
                        key = (
                            mapping[0] if mapping else None,
                            app.asset_scope,
                            app.instrument_id,
                            app.target_metric,
                            app.horizon,
                        )
                        mapped_keys.setdefault(key, []).append((factor.key, app.impact_id))
                duplicate_keys = {
                    pair for values in mapped_keys.values() if len(values) > 1 for pair in values
                }
                records = []
                promoted = set()
                for factor in extraction.factors:
                    mapping = mappings[factor.key]
                    for app in factor.applications:
                        verdict = index[(factor.key, app.impact_id)]
                        checks = program_checks(
                            context,
                            factor,
                            app,
                            verdict,
                            duplicate=(normalize_label(factor.raw_factor_label), app.impact_id)
                            in duplicates
                            or (factor.key, app.impact_id) in duplicate_keys,
                        )
                        if mapping is None:
                            checks["passed"] = False
                            checks["errors"].append("正式定义或别名存在歧义")
                            records.append(
                                {
                                    "candidate_key": factor.key,
                                    "impact_id": app.impact_id,
                                    "outcome": verdict.outcome,
                                    "checks": checks,
                                    "application_id": None,
                                }
                            )
                            continue
                        factor_id, basis = mapping
                        cur.execute(
                            "SELECT namespace,status,version FROM research_factor_definition WHERE id=%s FOR UPDATE",
                            (factor_id,),
                        )
                        definition = cur.fetchone()
                        if definition["status"] not in {"candidate", "reviewing", "active"}:
                            checks["passed"] = False
                            checks["errors"].append("定义生命周期不允许自动发布")
                        if (
                            definition["namespace"] != "public"
                            and definition["namespace"].split(".")[0] != app.asset_scope
                        ):
                            checks["passed"] = False
                            checks["errors"].append("正式定义资产范围不匹配")
                        impact = next(
                            (i for i in context["impacts"] if i["id"] == app.impact_id), {}
                        )
                        cur.execute(
                            """INSERT INTO research_factor_event
                            (event_id,impact_assessment_id,factor_id,raw_factor_label,raw_label_hash,raw_category,fact_state,
                            mapping_state,mapping_basis,mapping_version,asset_scope,instrument_id,target_metric,target_direction,
                            market_effect,horizon,strength,confidence,driver,model_name,prompt_version,evidence_ids_json,event_time,available_at)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                            (
                                context["event"]["id"],
                                app.impact_id if impact else None,
                                factor_id,
                                factor.raw_factor_label,
                                hashlib.sha256(
                                    normalize_label(factor.raw_factor_label).encode()
                                ).hexdigest(),
                                factor.category,
                                context["event"]["fact_state"],
                                "matched" if basis != "no_reliable_exact_match" else "candidate",
                                basis,
                                PIPELINE_VERSION,
                                app.asset_scope,
                                app.instrument_id,
                                app.target_metric,
                                app.target_direction,
                                impact.get("market_effect"),
                                app.horizon,
                                impact.get("strength"),
                                impact.get("confidence"),
                                impact.get("reason"),
                                policy.provider_model,
                                policy.pipeline_version,
                                encoded(app.evidence_ids),
                                context["event"].get("event_time"),
                                context["event"]["available_at"],
                            ),
                        )
                        extraction_id = int(cur.lastrowid)
                        isolated = review_input(context, extraction)
                        cur.execute(
                            """INSERT INTO research_factor_review_run
                            (factor_id,extraction_id,review_status,isolated_input_json,decision_json,evidence_ids_json,
                             conflict_json,program_checks_json,reviewer_model,prompt_version)
                            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                            (
                                factor_id,
                                extraction_id,
                                verdict.outcome,
                                encoded(isolated),
                                encoded(verdict.model_dump()),
                                encoded(verdict.evidence_ids),
                                encoded(checks["errors"]),
                                encoded(checks),
                                policy.reviewer_provider_model,
                                REVIEW_VERSION,
                            ),
                        )
                        review_id = int(cur.lastrowid)
                        app_id = None
                        if verdict.outcome == "approved" and checks["passed"]:
                            if definition["status"] != "active" and factor_id not in promoted:
                                cur.execute(
                                    "UPDATE research_factor_definition SET status='active',version=version+1 WHERE id=%s",
                                    (factor_id,),
                                )
                                transitions = (
                                    [
                                        ("candidate", "reviewing"),
                                        ("reviewing", "active"),
                                    ]
                                    if definition["status"] == "candidate"
                                    else [("reviewing", "active")]
                                )
                                for before, after in transitions:
                                    cur.execute(
                                        """INSERT INTO research_factor_lifecycle_event
                                        (factor_id,from_status,to_status,reason,evidence_ids_json,effective_at,version,actor)
                                        VALUES (%s,%s,%s,%s,%s,NOW(6),%s,'p3-independent-review')""",
                                        (
                                            factor_id,
                                            before,
                                            after,
                                            "reviewer 与程序双门通过",
                                            encoded(verdict.evidence_ids),
                                            definition["version"] + 1,
                                        ),
                                    )
                                promoted.add(factor_id)
                            cur.execute(
                                """INSERT INTO research_factor_application
                                (factor_id,asset_scope,instrument_id,target_metric,horizon,application_status,
                                 research_eligible,validation_eligible,forecast_eligible,strategy_eligible,
                                 limitations_json,evidence_ids_json,updated_by)
                                VALUES (%s,%s,%s,%s,%s,'eligible',1,0,0,0,%s,%s,%s)
                                ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                                (
                                    factor_id,
                                    app.asset_scope,
                                    app.instrument_id,
                                    app.target_metric,
                                    app.horizon,
                                    encoded(
                                        [
                                            "P3 research only; P4 not passed; no forecast or strategy qualification"
                                        ]
                                    ),
                                    encoded(app.evidence_ids),
                                    "p3-pipeline:" + marker.split(":")[1],
                                ),
                            )
                            app_id = int(cur.lastrowid)
                        records.append(
                            {
                                "candidate_key": factor.key,
                                "impact_id": app.impact_id,
                                "factor_id": factor_id,
                                "extraction_id": extraction_id,
                                "review_id": review_id,
                                "outcome": verdict.outcome,
                                "checks": checks,
                                "application_id": app_id,
                                "mapping_basis": basis,
                            }
                        )
                result = {
                    "event_id": context["event"]["id"],
                    "context_sha256": snapshot_hash(context),
                    "records": records,
                    "applications": sum(r["application_id"] is not None for r in records),
                }
                cur.execute(
                    """INSERT INTO task_runs (task_name,task_type,idempotency_key,status,payload_json,result_json,finished_at)
                    VALUES ('factor_event_publication','p3_event',%s,'completed',%s,%s,NOW())""",
                    (
                        marker,
                        encoded(
                            {"pipeline_version": PIPELINE_VERSION, "batch_run_id": session.run_id}
                        ),
                        encoded(result),
                    ),
                )
            conn.commit()
            return result
