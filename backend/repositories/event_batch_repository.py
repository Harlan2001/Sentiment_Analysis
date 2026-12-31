"""持久化事件分析批次和子任务租约，阻止过期执行器覆盖后续批次结果。"""

from __future__ import annotations

import uuid

from backend.common.database import build_in_placeholders
from backend.common.llm_budget import BatchStopped
from backend.common.task_logging import finish_task_run, start_task_run
from backend.repositories.analysis_batch_repository import AnalysisBatchRepository, BatchBusy
from backend.repositories.event_analysis_repository import EventAnalysisRepository
from backend.task_execution.queue import AITaskQueue, TaskHandle


class EventBatchRepository(AnalysisBatchRepository):
    task_name = "event_analysis_batch"
    key_prefix = "p2-batch:"

    def require_original_paid_ledger(self, conn, policy, run_id):
        """在计划预留锁内核对原始费用记录，防止换用新键后漏计已发生的调用。"""
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id FROM task_runs WHERE task_name=%s AND id<>%s
                AND JSON_UNQUOTE(JSON_EXTRACT(payload_json,'$.policy.approved_plan_sha256'))=%s
                AND CAST(JSON_UNQUOTE(JSON_EXTRACT(result_json,'$.requests')) AS UNSIGNED)>0
                LIMIT 1""",
                (self.task_name, run_id, policy.approved_plan_sha256),
            )
            if cur.fetchone():
                raise BatchStopped("同一获批计划已有付费账本，须用原幂等键恢复；禁止另建键清零费用")
        conn.commit()

    def verify_target(self, expected_uuid: str):
        with self._connection() as conn:
            self.require_test(conn)
            with conn.cursor() as cur:
                cur.execute("SELECT @@server_uuid AS uuid")
                if expected_uuid and str(cur.fetchone()["uuid"]) != expected_uuid:
                    raise ValueError("测试服务器身份不匹配")

    def selected_news(self, policy):
        """同时应用指定新闻编号、时间窗口和批次上限，避免选入范围外的记录。"""
        with self._connection() as conn:
            self.require_test(conn)
            with conn.cursor() as cur:
                slots = build_in_placeholders(policy.news_ids)
                cur.execute(
                    f"""SELECT id,title,content,pub_time,source,url,global_uid,author,source_news_id
                    FROM news WHERE id IN ({slots}) AND pub_time >= %s AND pub_time <= %s
                    ORDER BY pub_time DESC,id DESC LIMIT %s""",
                    (*policy.news_ids, policy.start_time, policy.end_time, policy.limit),
                )
                return list(cur.fetchall())

    def cached(self, news, policy, source_hash=None) -> bool:
        """核对模型、提示词和原文版本，只有各资产所需结果完整时才可复用。"""
        from backend.event_analysis.prompts import ASSET_PROMPT_VERSIONS

        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT t.id FROM research_event_analysis_task t
                    JOIN research_event_evidence_link l ON l.event_id=t.event_id
                    JOIN research_evidence_item e ON e.id=l.evidence_id
                    WHERE t.news_id=%s AND t.status='completed' AND t.requested_model=%s
                    AND t.prompt_version=%s AND e.source_table='news' AND e.source_id=%s
                    AND e.content_hash=%s""",
                    (
                        news["id"],
                        policy.model_name,
                        policy.prompt_version,
                        str(news["id"]),
                        source_hash or dict(policy.news_hashes)[news["id"]],
                    ),
                )
                if not cur.fetchone():
                    return False
                cur.execute(
                    """SELECT i.asset_scope,i.instrument_id,i.prompt_version,i.provider_model,
                    i.data_cutoff_at,i.analysis_state FROM research_event_analysis_task t
                    JOIN research_event_impact i ON i.event_id=t.event_id
                    WHERE t.news_id=%s AND i.is_current=1 AND i.model_name=%s""",
                    (news["id"], policy.model_name),
                )
                rows = cur.fetchall()
        return (
            set(r["asset_scope"] for r in rows) == set(ASSET_PROMPT_VERSIONS)
            and {r["instrument_id"] for r in rows if r["asset_scope"] == "ust"}
            == {"2Y", "5Y", "10Y", "30Y"}
            and all(
                r["prompt_version"] == ASSET_PROMPT_VERSIONS[r["asset_scope"]]
                and r["provider_model"] == policy.provider_model
                and r["data_cutoff_at"] == policy.cutoff_utc.replace(tzinfo=None)
                and r["analysis_state"]
                in {"impact_identified", "insufficient_evidence", "no_significant_impact"}
                for r in rows
            )
        )

    def duplicate_completed(self, news, policy) -> bool:
        """只在近期已完成的候选范围内查重，并在服务端复核匹配记录的结果完整性。"""
        # 只在服务端比较近期已完成的候选项，避免载入历史正文。
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """SELECT n.id,SHA2(CONCAT(n.title,CHAR(10),COALESCE(n.content,'')),256) AS hash
                    FROM news n JOIN research_event_analysis_task t ON t.news_id=n.id
                    WHERE n.id<>%s AND n.pub_time>=%s AND n.pub_time<=%s
                    AND t.status='completed' AND t.prompt_version=%s AND t.requested_model=%s
                    AND SHA2(n.content,256)=SHA2(%s,256)""",
                    (
                        news["id"],
                        policy.start_time,
                        policy.end_time,
                        policy.prompt_version,
                        policy.model_name,
                        news.get("content") or "",
                    ),
                )
                rows = cur.fetchall()
        return any(self.cached({"id": r["id"]}, policy, source_hash=r["hash"]) for r in rows)

    def claim_news(
        self, news_id, owner, policy, batch_run_id, *, lease_seconds, previous_run_id=None
    ):
        """在已持有新闻锁的前提下领取任务，只允许恢复本批次租约过期的子任务。"""
        with self._connection() as conn:
            self.require_test(conn)
            with conn.cursor() as cur:
                cur.execute(
                    """INSERT INTO research_event_analysis_task
                    (news_id,owner_username,status,requested_model,prompt_version)
                    VALUES (%s,%s,'draft',%s,%s) ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                    (news_id, owner, policy.model_name, policy.prompt_version),
                )
                cur.execute(
                    """SELECT *,lease_expires_at>NOW(6) AS live
                    FROM research_event_analysis_task WHERE news_id=%s FOR UPDATE""",
                    (news_id,),
                )
                task = cur.fetchone()
                if task["status"] in {"queued", "analyzing"}:
                    if (
                        task["status"] == "queued"
                        or task["live"]
                        or not previous_run_id
                        or task["active_run_id"] != previous_run_id
                    ):
                        raise BatchBusy("P2 领域任务仍有活动租约或不属于本次恢复")
                    finish_task_run(
                        conn,
                        previous_run_id,
                        "failed",
                        error_message="过期且无活动批执行器；保留阶段断点",
                    )
                token = str(uuid.uuid4())
                run_id = start_task_run(
                    conn,
                    f"event_analysis:{task['id']}",
                    "ai_task",
                    f"p2-child:{batch_run_id}:{news_id}:{token}",
                    {"batch_run_id": batch_run_id, "news_id": news_id},
                )
                cur.execute(
                    """UPDATE research_event_analysis_task SET status='analyzing',stage='loading',
                    owner_username=%s,requested_model=%s,prompt_version=%s,error_message=NULL,
                    lease_token=%s,active_run_id=%s,lease_expires_at=DATE_ADD(NOW(6),INTERVAL %s SECOND)
                    WHERE id=%s""",
                    (
                        owner,
                        policy.model_name,
                        policy.prompt_version,
                        token,
                        run_id,
                        lease_seconds,
                        task["id"],
                    ),
                )
            conn.commit()
        return TaskHandle(
            "event_analysis", str(task["id"]), owner, token, run_id, policy.model_name
        )

    def heartbeat_news(self, handle, lease_seconds):
        return AITaskQueue.from_environment().heartbeat(handle, lease_seconds=lease_seconds)

    def fail_news(self, handle, reason):
        return AITaskQueue.from_environment().fail(handle, reason)

    def event_repository(self):
        return EventAnalysisRepository.from_environment()

    def recover(self, run_id, **kwargs):
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT task_name FROM task_runs WHERE id=%s", (run_id,))
                row = cur.fetchone()
        if not row or row["task_name"] != self.task_name:
            return {"run_id": run_id, "eligible": False, "reason": "not_p2_batch"}
        return super().recover(run_id, **kwargs)
