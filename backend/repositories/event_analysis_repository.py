"""公共事件、证据、多资产影响与分析任务仓储。"""

from __future__ import annotations

import hashlib
import json
from contextlib import contextmanager, nullcontext
from datetime import datetime
from typing import Any

from backend.common.database import build_in_placeholders
from backend.common.datetime_util import local_datetime
from backend.common.task_logging import add_task_event, finish_task_run
from backend.event_analysis.policy import NEWS_START
from backend.repositories.base import BaseRepository, ExecutionLeaseError, serialize_row


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


class EventAnalysisRepository(BaseRepository):
    def get_news(self, news_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT id, title, content, pub_time, source, url, global_uid,
                              author, source_news_id
                         FROM news WHERE id = %s LIMIT 1""",
                    (news_id,),
                )
                row = cursor.fetchone()
        return serialize_row(row)

    def submit_factors_for_news(self, news_id, *, dry_run=False):
        from backend.factor.service import enqueue_event_factors

        return enqueue_event_factors(news_id, dry_run=dry_run)

    def ensure_task(
        self,
        news_id: int,
        owner_username: str,
        *,
        requested_model: str,
        prompt_version: str,
        connection: Any | None = None,
    ) -> dict[str, Any]:
        """为新闻创建或复用事件分析任务，可参与调用方已有的提交事务。"""
        with nullcontext(connection) if connection is not None else self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_event_analysis_task
                           (news_id, owner_username, status, requested_model, prompt_version)
                       VALUES (%s, %s, 'draft', %s, %s)
                       ON DUPLICATE KEY UPDATE
                           id = LAST_INSERT_ID(id)""",
                    (news_id, owner_username, requested_model, prompt_version),
                )
                cursor.execute(
                    "SELECT * FROM research_event_analysis_task WHERE news_id = %s FOR UPDATE",
                    (news_id,),
                )
                row = cursor.fetchone()
            if connection is None:
                conn.commit()
        return serialize_row(row) or {}

    def enqueue_news_task(
        self, news_id, owner, model, prompt_version, *, force=False, submission_run_id=None
    ) -> dict:
        """核对任务当前状态及本次提交记录，防止相同批次重复排队。"""
        from backend.task_execution.queue import AITaskQueue

        with self._connection() as conn:
            task = self.ensure_task(
                news_id, owner, requested_model=model, prompt_version=prompt_version,
                connection=conn,
            )
            with conn.cursor() as cursor:
                if submission_run_id is not None:
                    cursor.execute(
                        """SELECT id FROM task_events WHERE task_run_id=%s
                           AND news_id=%s AND event_type='p2_submitted' LIMIT 1""",
                        (submission_run_id, news_id),
                    )
                    if cursor.fetchone():
                        conn.commit()
                        return {**task, "enqueued": False}
                allowed = ("draft", "failed", "completed", "skipped") if force else ("draft",)
                if task["status"] not in allowed:
                    conn.commit()
                    return {**task, "enqueued": False}
                cursor.execute(
                    """UPDATE research_event_analysis_task
                       SET owner_username=%s, requested_model=%s, prompt_version=%s,
                           completed_at=NULL WHERE id=%s""",
                    (owner, model, prompt_version, task["id"]),
                )
                queued = AITaskQueue.from_environment().enqueue(
                    "event_analysis", task["id"], allowed_statuses=allowed, connection=conn,
                )
                if queued and submission_run_id is not None:
                    add_task_event(
                        conn, submission_run_id, "p2_submitted", "已提交四资产分析",
                        news_id=news_id, status="queued", payload={"task_id": task["id"]},
                    )
            conn.commit()
        return {
            **task, "status": "queued", "owner_username": owner, "requested_model": model,
            "prompt_version": prompt_version, "enqueued": queued,
        }

    def pipeline_news(self, policy: dict, cursor: dict | None, batch_size: int) -> list[dict]:
        """按发布时间和编号倒序读取下一页，区分未指定新闻范围与显式空列表。"""
        if policy["news_ids"] == []:
            return []
        where = ["n.pub_time >= %s", "n.pub_time <= %s"]
        params: list[Any] = [max(local_datetime(policy["start_time"]), NEWS_START),
                             policy["end_time"]]
        if policy["news_ids"] is not None:
            where.append(f"n.id IN ({build_in_placeholders(policy['news_ids'])})")
            params.extend(policy["news_ids"])
        if cursor:
            where.append("(n.pub_time < %s OR (n.pub_time=%s AND n.id<%s))")
            params.extend([cursor["pub_time"], cursor["pub_time"], cursor["news_id"]])
        params.append(batch_size)
        with self._connection() as conn:
            with conn.cursor() as query:
                query.execute(
                    f"""SELECT n.id AS news_id,n.pub_time,n.title,n.content,t.status
                        FROM news n LEFT JOIN research_event_analysis_task t ON t.news_id=n.id
                        WHERE {' AND '.join(where)} ORDER BY n.pub_time DESC,n.id DESC
                        LIMIT %s""", tuple(params),
                )
                return [serialize_row(row) for row in query.fetchall()]

    @contextmanager
    def pipeline_submission(self, key: str):
        """在数据库会话中持有提交锁，进程中断后可沿用原游标恢复。"""
        from backend.task_execution.queue import TaskConflictError

        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT DATABASE() AS db")
                database = cursor.fetchone()["db"]
                lock = "p2-submit:" + hashlib.sha256(f"{database}:{key}".encode()).hexdigest()[:48]
                cursor.execute("SELECT GET_LOCK(%s,0) AS acquired", (lock,))
                acquired = cursor.fetchone()["acquired"] == 1
            conn.commit()
            if not acquired:
                raise TaskConflictError("相同触发正在提交，请稍后使用原幂等键重试")
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        "SELECT * FROM task_runs WHERE idempotency_key=%s",
                        ("p2-trigger:" + key,),
                    )
                    previous = serialize_row(cursor.fetchone())
                conn.commit()
                yield conn, previous
            finally:
                conn.rollback()
                with conn.cursor() as cursor:
                    cursor.execute("SELECT RELEASE_LOCK(%s)", (lock,))
                conn.commit()

    def start_submission(self, conn, key, policy) -> int:
        """原样保存幂等重放需要的参数，日志脱敏只作用于诊断输出。"""
        with conn.cursor() as cursor:
            cursor.execute(
                """INSERT INTO task_runs
                   (task_name,task_type,idempotency_key,status,payload_json,
                    started_at,created_at,updated_at)
                   VALUES (%s,%s,%s,'running',%s,NOW(),NOW(),NOW())""",
                ("event_analysis_submission", "pipeline", "p2-trigger:" + key, _json(policy)),
            )
            run_id = cursor.lastrowid
        conn.commit()
        return run_id

    def save_submission(self, conn, run_id, state, *, status="running") -> None:
        with conn.cursor() as cursor:
            cursor.execute(
                """UPDATE task_runs SET result_json=%s,status=%s,total_count=%s,
                   processed_count=%s,finished_at=IF(%s='running',NULL,NOW()) WHERE id=%s""",
                (_json(state), status, state["selected_count"], state["selected_count"],
                 status, run_id),
            )
        conn.commit()

    def skip_task(self, task_id, lease_token, run_id, reason) -> None:
        """仅允许持有当前租约的执行器跳过新闻，同时记录跳过原因。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                changed = cursor.execute(
                    """UPDATE research_event_analysis_task SET status='skipped',stage='skipped',
                       error_message=%s,lease_token=NULL,lease_expires_at=NULL,
                       active_run_id=NULL,completed_at=NOW(6)
                       WHERE id=%s AND status='analyzing' AND lease_token=%s
                       AND active_run_id=%s AND lease_expires_at>NOW(6)""",
                    (reason, task_id, lease_token, run_id),
                )
                if changed != 1:
                    raise ExecutionLeaseError("事件分析租约已失效")
                finish_task_run(conn, run_id, "skipped", result={"reason": reason})
                add_task_event(conn, run_id, "skipped", reason, status="skipped")
            conn.commit()

    def get_task(self, task_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM research_event_analysis_task WHERE id = %s",
                    (task_id,),
                )
                row = cursor.fetchone()
        return serialize_row(row)

    def upsert_news_evidence(self, news: dict[str, Any]) -> dict[str, Any]:
        """按新闻及内容版本保存公共证据，保留原始来源和可见时间。"""
        raw_content = str(news.get("content") or "")
        content = raw_content.strip()
        excerpt = content[:12000] or str(news.get("title") or "")
        import hashlib

        content_hash = hashlib.sha256(
            f"{news.get('title') or ''}\n{raw_content}".encode("utf-8")
        ).hexdigest()
        source_version = content_hash[:32]
        available_at = news.get("pub_time") or datetime.now()
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_evidence_item
                           (evidence_type, source_table, source_id, source_version,
                            source_name, source_url, content_nature, title, excerpt,
                           published_at, available_at, content_hash, authorization_scope)
                       VALUES ('news', 'news', %s, %s, %s, %s, 'reported_material',
                               %s, %s, %s, %s, %s, 'public')
                       ON DUPLICATE KEY UPDATE
                           source_name=VALUES(source_name), source_url=VALUES(source_url),
                           title=VALUES(title), excerpt=VALUES(excerpt),
                           published_at=VALUES(published_at), available_at=VALUES(available_at)""",
                    (
                        str(news["id"]),
                        source_version,
                        news.get("source"),
                        news.get("url"),
                        news.get("title"),
                        excerpt,
                        news.get("pub_time"),
                        available_at,
                        content_hash,
                    ),
                )
                cursor.execute(
                    """SELECT * FROM research_evidence_item
                         WHERE source_table='news' AND source_id=%s AND source_version=%s""",
                    (str(news["id"]), source_version),
                )
                row = cursor.fetchone()
            conn.commit()
        return serialize_row(row) or {}

    def upsert_event(
        self,
        *,
        event_key: str,
        family_key: str,
        canonical_title: str,
        family_title: str,
        event_type: str,
        fact_state: str,
        summary: str,
        event_time: datetime | None,
        event_time_precision: str,
        published_at: datetime | str | None,
        available_at: datetime | str,
        dedup_version: str,
        is_material_update: bool = False,
    ) -> dict[str, Any]:
        """区分同一事件的转载与实质更新，维护事件家族、版本和父事件关系。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_event_family (canonical_key, title)
                       VALUES (%s, %s)
                       ON DUPLICATE KEY UPDATE title=VALUES(title)""",
                    (family_key, family_title),
                )
                cursor.execute(
                    "SELECT id FROM research_event_family WHERE canonical_key=%s",
                    (family_key,),
                )
                family_id = int(cursor.fetchone()["id"])
                parent_event_id = None
                if is_material_update:
                    cursor.execute(
                        """SELECT id FROM research_public_event
                            WHERE family_id=%s AND canonical_key<>%s
                            ORDER BY COALESCE(event_time,published_at,created_at) DESC,id DESC LIMIT 1""",
                        (family_id, event_key),
                    )
                    parent = cursor.fetchone()
                    parent_event_id = int(parent["id"]) if parent else None
                cursor.execute(
                    """INSERT INTO research_public_event
                           (family_id, parent_event_id, canonical_key, canonical_title, event_type, fact_state,
                            summary, event_time, event_time_precision, published_at,
                            available_at, dedup_version)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                       ON DUPLICATE KEY UPDATE
                           family_id=VALUES(family_id), summary=VALUES(summary),
                           fact_state=VALUES(fact_state),
                           available_at=LEAST(available_at, VALUES(available_at))""",
                    (
                        family_id,
                        parent_event_id,
                        event_key,
                        canonical_title,
                        event_type,
                        fact_state,
                        summary,
                        event_time,
                        event_time_precision,
                        published_at,
                        available_at,
                        dedup_version,
                    ),
                )
                cursor.execute(
                    "SELECT * FROM research_public_event WHERE canonical_key=%s",
                    (event_key,),
                )
                row = cursor.fetchone()
            conn.commit()
        return serialize_row(row) or {}

    def link_evidence(
        self, event_id: int, evidence_id: int, *, quote_text: str | None = None
    ) -> None:
        """建立事件与原文证据的关联，允许同一关系重复提交。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO research_event_evidence_link
                           (event_id, evidence_id, relationship, quote_text)
                       VALUES (%s, %s, 'supports', %s)
                       ON DUPLICATE KEY UPDATE quote_text=VALUES(quote_text)""",
                    (event_id, evidence_id, quote_text),
                )
            conn.commit()

    def complete_task(
        self,
        task_id: int,
        *,
        event_id: int,
        impacts: list[dict[str, Any]],
        model_name: str,
        provider_model: str,
        data_cutoff_at: datetime | str,
        lease_token: str,
        run_id: int,
        task_status: str = "completed",
    ) -> None:
        """在同一事务中更新事件及各资产影响，检查执行租约，失败资产保留已有有效结果。"""
        if task_status not in {"completed", "failed"}:
            raise ValueError("无效事件任务终态")
        failed_scopes = sorted({
            item["asset_scope"] for item in impacts if item["analysis_state"] == "analysis_failed"
        })
        with self._connection() as conn:
            with conn.cursor() as cursor:
                # 多条新闻可能归入同一事件，替换当前版本时按事件串行处理。
                cursor.execute("SELECT id FROM research_public_event WHERE id=%s FOR UPDATE",
                               (event_id,))
                cursor.execute(
                    """SELECT DISTINCT asset_scope FROM research_event_impact
                       WHERE event_id=%s AND model_name=%s AND is_current=1
                       AND analysis_state IN
                       ('impact_identified','insufficient_evidence','no_significant_impact')""",
                    (event_id, model_name),
                )
                preserved = {row["asset_scope"] for row in cursor.fetchall()} & set(failed_scopes)
                for asset_scope in {item["asset_scope"] for item in impacts}:
                    if asset_scope in preserved:
                        continue
                    cursor.execute(
                        """UPDATE research_event_impact SET is_current=0
                            WHERE event_id=%s AND asset_scope=%s AND model_name=%s
                              AND is_current=1""",
                        (event_id, asset_scope, model_name),
                    )
                for impact in impacts:
                    if impact["asset_scope"] in preserved:
                        continue
                    updates = """
                                target_direction=VALUES(target_direction),
                                market_effect=VALUES(market_effect),
                                analysis_state=VALUES(analysis_state), horizon=VALUES(horizon),
                                strength=VALUES(strength), confidence=VALUES(confidence),
                                reason=VALUES(reason),
                                transmission_path_json=VALUES(transmission_path_json),
                                decomposition_json=VALUES(decomposition_json),
                                invalidations_json=VALUES(invalidations_json),
                                evidence_ids_json=VALUES(evidence_ids_json),
                                provider_model=VALUES(provider_model),
                                data_cutoff_at=VALUES(data_cutoff_at),
                                task_run_id=VALUES(task_run_id), is_current=1,
                                generated_at=CURRENT_TIMESTAMP(6)"""
                    if impact["analysis_state"] == "analysis_failed":
                        # 重试失败时保留相同版本键下已有的有效结果。
                        updates = "is_current=IF(analysis_state='analysis_failed',1,is_current)"
                    cursor.execute(
                        f"""INSERT INTO research_event_impact
                               (event_id, asset_scope, instrument_id, target_metric,
                                target_direction, market_effect, analysis_state, horizon,
                                strength, confidence, reason, transmission_path_json,
                                decomposition_json, invalidations_json, evidence_ids_json,
                                model_name, provider_model, prompt_version, task_run_id,
                                data_cutoff_at, is_current)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,1)
                           ON DUPLICATE KEY UPDATE {updates}""",
                        (
                            event_id,
                            impact["asset_scope"],
                            impact["instrument_id"],
                            impact["target_metric"],
                            impact.get("target_direction"),
                            impact.get("market_effect"),
                            impact["analysis_state"],
                            impact.get("horizon"),
                            impact.get("strength"),
                            impact.get("confidence"),
                            impact.get("reason"),
                            _json(impact.get("transmission_path", [])),
                            _json(impact.get("decomposition", {})),
                            _json(impact.get("invalidations", [])),
                            _json(impact.get("evidence_ids", [])),
                            model_name,
                            provider_model,
                            impact["prompt_version"],
                            run_id,
                            data_cutoff_at,
                        ),
                    )
                affected = cursor.execute(
                    """UPDATE research_event_analysis_task
                          SET event_id=%s, status=%s, stage=%s,
                              error_message=%s, lease_token=NULL, lease_expires_at=NULL,
                              active_run_id=NULL, completed_at=CURRENT_TIMESTAMP(6)
                        WHERE id=%s AND status='analyzing' AND lease_token=%s
                          AND active_run_id=%s AND lease_expires_at>NOW(6)""",
                    (event_id, task_status, "succeeded" if task_status == "completed" else "failed",
                     "部分或全部资产失败；已保留有效结果" if failed_scopes else None,
                     task_id, lease_token, run_id),
                )
                if affected != 1:
                    conn.rollback()
                    raise ExecutionLeaseError("事件分析租约已失效，未写入结果")
                finish_task_run(
                    conn,
                    run_id,
                    "succeeded" if task_status == "completed" else "failed",
                    processed_count=len(impacts),
                    result={"event_id": event_id, "impact_count": len(impacts),
                            "failed_assets": failed_scopes, "preserved_assets": sorted(preserved)},
                )
                if failed_scopes:
                    add_task_event(
                        conn, run_id, "asset_failures", "部分资产失败，已有有效结果保留",
                        payload={"failures": [i for i in impacts
                                              if i["analysis_state"] == "analysis_failed"]},
                    )
                add_task_event(conn, run_id,
                    "succeeded" if task_status == "completed" else "failed",
                    "公共事件及资产状态已保存",
                    status="succeeded" if task_status == "completed" else "failed")
            if task_status == "completed":
                from backend.factor.service import enqueue_event_factors

                enqueue_event_factors(p2_task_id=task_id, p2_run_id=run_id, connection=conn)
            conn.commit()

    def list_impacts_by_news_ids(self, news_ids: list[int]) -> dict[int, list[dict[str, Any]]]:
        """批量读取每条新闻当前模型的资产影响，重试期间仍可展示已保存结果。"""
        if not news_ids:
            return {}
        placeholders = build_in_placeholders(news_ids)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT t.news_id, i.*
                          FROM research_event_analysis_task t
                          JOIN research_event_impact i ON i.event_id=t.event_id
                         WHERE t.news_id IN ({placeholders}) AND i.is_current=1
                           AND i.model_name=t.requested_model
                         ORDER BY i.asset_scope, i.instrument_id""",
                    tuple(news_ids),
                )
                rows = cursor.fetchall()
        result: dict[int, list[dict[str, Any]]] = {}
        for row in rows:
            item = serialize_row(row) or {}
            result.setdefault(int(item.pop("news_id")), []).append(item)
        return result

    def get_event_detail(
        self, event_id: int, *, include_internal_evidence: bool = False,
        model_name: str | None = None,
    ) -> dict[str, Any] | None:
        """按事件编号装配事件信息、关联证据和资产研判，便于追溯原始新闻。"""
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM research_public_event WHERE id=%s", (event_id,))
                event = serialize_row(cursor.fetchone())
                if not event:
                    return None
                model_filter = " AND model_name=%s" if model_name else ""
                cursor.execute(
                    f"""SELECT * FROM research_event_impact WHERE event_id=%s AND is_current=1
                        {model_filter} ORDER BY asset_scope,instrument_id""",
                    (event_id, model_name) if model_name else (event_id,),
                )
                impacts = [serialize_row(row) or {} for row in cursor.fetchall()]
                scope_sql = "" if include_internal_evidence else " AND e.authorization_scope='public'"
                cursor.execute(
                    f"""SELECT e.*, l.relationship, l.quote_text, l.location_json
                         FROM research_event_evidence_link l
                         JOIN research_evidence_item e ON e.id=l.evidence_id
                        WHERE l.event_id=%s{scope_sql} ORDER BY e.available_at,e.id""",
                    (event_id,),
                )
                evidence = [serialize_row(row) or {} for row in cursor.fetchall()]
        return {**event, "asset_impacts": impacts, "evidence": evidence}

    def list_impact_versions(
        self, event_id: int, asset_scope: str, instrument_id: str | None = None
    ) -> list[dict[str, Any]]:
        """按资产及标的查询影响记录的历史版本，用于比较不同轮次的结论。"""
        where = "event_id=%s AND asset_scope=%s"
        params: list[Any] = [event_id, asset_scope]
        if instrument_id:
            where += " AND instrument_id=%s"
            params.append(instrument_id)
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT * FROM research_event_impact WHERE {where}
                         ORDER BY generated_at DESC,id DESC""",
                    tuple(params),
                )
                rows = cursor.fetchall()
        return [serialize_row(row) or {} for row in rows]

    def get_news_event_detail(self, news_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT event_id,requested_model FROM research_event_analysis_task
                        WHERE news_id=%s AND event_id IS NOT NULL LIMIT 1""",
                    (news_id,),
                )
                row = cursor.fetchone()
        return self.get_event_detail(
            int(row["event_id"]), model_name=row["requested_model"],
        ) if row else None

    def get_evidence(self, evidence_id: int) -> dict[str, Any] | None:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT * FROM research_evidence_item WHERE id=%s", (evidence_id,))
                row = cursor.fetchone()
        return serialize_row(row)
