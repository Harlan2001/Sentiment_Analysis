"""协调因子分析的业务状态与统一任务队列，将因子明细保存在研究表中。"""

from contextlib import nullcontext

from backend.common.task_logging import add_task_event, finish_task_run
from backend.event_analysis.policy import NEWS_START
from backend.factor.pipeline_contracts import PIPELINE_VERSION, snapshot_hash
from backend.factor.pipeline_prompts import prompt_digest
from backend.repositories.base import BaseRepository, ExecutionLeaseError, serialize_row
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository, encoded
from backend.task_execution.queue import AITaskQueue


class FactorAnalysisTaskRepository(BaseRepository):
    @staticmethod
    def matches_current(task, context):
        return bool(context and task["pipeline_version"] == PIPELINE_VERSION
                    and task["prompt_sha256"] == prompt_digest()
                    and snapshot_hash(context) == task["context_sha256"])

    @staticmethod
    def approved_records(proof):
        return [r for r in proof["result_json"].get("records", [])
                if r.get("outcome") == "approved" and r.get("checks", {}).get("passed")
                and r.get("application_id") is not None]

    @staticmethod
    def factor_item(row, publication_key):
        item = serialize_row(row)
        if not item or not item.pop("program_checks_json").get("passed"):
            return None
        item["evidence_ids"] = item.pop("evidence_ids_json")
        return {**item, "factor_ref": f"r-{item['factor_id']}", "publication_key": publication_key}

    def get_task(self, task_id, *, connection=None):
        return self._get("id=%s", task_id, connection)

    def get_by_key(self, task_key, *, connection=None):
        return self._get("task_key=%s", task_key, connection)

    def _get(self, condition, value, connection):
        with nullcontext(connection) if connection is not None else self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(f"SELECT * FROM research_factor_analysis_task WHERE {condition}",
                               (value,))
                return serialize_row(cursor.fetchone())

    def ensure_task(self, conn, context, settings, task_key, reason=None):
        """为当前事件及输入版本创建因子任务，重复提交时返回已有任务状态。"""
        with conn.cursor() as cursor:
            cursor.execute(
                """INSERT INTO research_factor_analysis_task
                   (task_key,news_id,event_id,p2_run_id,owner_username,context_sha256,
                    requested_model,reviewer_model,provider_model,reviewer_provider_model,
                    pipeline_version,prompt_sha256,status,stage,error_message,completed_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                           IF(%s IS NULL,NULL,NOW(6)))
                   ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                (task_key, context["news_id"], context["event"]["id"], context["p2_run_id"],
                 context["owner_username"], snapshot_hash(context), settings.model_name,
                 settings.reviewer_model, settings.provider_model, settings.reviewer_provider_model,
                 settings.pipeline_version, settings.prompt_sha256,
                 "skipped" if reason else "draft", "skipped" if reason else "draft", reason, reason),
            )
            cursor.execute("SELECT * FROM research_factor_analysis_task WHERE task_key=%s FOR UPDATE",
                           (task_key,))
            task = serialize_row(cursor.fetchone())
        queued = False
        if task["status"] == "draft":
            queued = AITaskQueue.from_environment().enqueue(
                "factor_analysis", task["id"], allowed_statuses=("draft",), connection=conn,
            )
        return {**task, "status": "queued" if queued else task["status"], "enqueued": queued}

    def require_lease(self, conn, handle):
        """写入结果前核对任务和租约，防止超时的旧执行者覆盖新结果。"""
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT id FROM research_factor_analysis_task WHERE id=%s
                   AND status='analyzing' AND lease_token=%s AND active_run_id=%s
                   AND lease_expires_at>NOW(6) FOR UPDATE""",
                (handle.domain_id, handle.lease_token, handle.run_id),
            )
            if cursor.fetchone() is None:
                raise ExecutionLeaseError("P3 执行租约已失效")

    def record_input(self, handle, context):
        with self._connection() as conn:
            self.require_lease(conn, handle)
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE task_runs SET payload_json=%s WHERE id=%s",
                    (encoded({"task_type": "factor_analysis", "domain_id": handle.domain_id,
                              "owner": handle.owner_username, "context": context}), handle.run_id),
                )
            conn.commit()

    def record_stage(self, handle, stage, raw):
        with self._connection() as conn:
            self.require_lease(conn, handle)
            add_task_event(conn, handle.run_id, stage, "因子阶段响应已保存",
                           status="running", payload={"raw": raw})
            conn.commit()

    def finish(self, conn, handle, status, result, reason=None):
        """仅在租约仍有效时提交因子任务的终态、结果和失败原因。"""
        self.require_lease(conn, handle)
        with conn.cursor() as cursor:
            cursor.execute(
                """UPDATE research_factor_analysis_task SET status=%s,stage=%s,error_message=%s,
                   completed_at=NOW(6),lease_token=NULL,lease_expires_at=NULL,active_run_id=NULL
                   WHERE id=%s""", (status, status, reason, handle.domain_id),
            )
        execution_status = "succeeded" if status == "completed" else "skipped"
        finish_task_run(conn, handle.run_id, execution_status, result=result)
        add_task_event(conn, handle.run_id, status, reason or "因子处理及发布已完成",
                       status=execution_status)
        from backend.analysis.synthesis import enqueue_event_synthesis

        enqueue_event_synthesis(int(handle.domain_id), connection=conn)

    def skip(self, handle, reason):
        with self._connection() as conn:
            self.finish(conn, handle, "skipped", {"reason": reason}, reason)
            conn.commit()
        from backend.task_execution.dispatcher import wake_dispatcher

        wake_dispatcher()

    def current_result(self, news_id=None, *, task_id=None, connection=None, lock=False):
        """为展示和后续任务提供同一份当前因子结果，支持读取当前事务尚未提交的交接数据。"""
        empty = {"research_factors": [], "factor_analysis": {"status": "not_started"},
                 "task": None, "context": None, "publication": None}
        suffix = " FOR UPDATE" if lock else ""
        with nullcontext(connection) if connection is not None else self._connection() as conn:
            with conn.cursor() as cursor:
                if task_id is not None:
                    cursor.execute("SELECT * FROM research_factor_analysis_task WHERE id=%s" + suffix,
                                   (task_id,))
                    tasks = [serialize_row(row) for row in cursor.fetchall()]
                else:
                    cursor.execute(
                        """SELECT t.event_id,t.requested_model FROM news n
                       JOIN research_event_analysis_task t ON t.news_id=n.id
                       WHERE n.id=%s AND n.pub_time>=%s AND t.event_id IS NOT NULL""" + suffix,
                        (news_id, NEWS_START),
                    )
                    source = cursor.fetchone()
                    if not source:
                        return empty
                    cursor.execute(
                        """SELECT * FROM research_factor_analysis_task
                           WHERE event_id=%s AND requested_model=%s ORDER BY id DESC""" + suffix,
                        (source["event_id"], source["requested_model"]),
                    )
                    tasks = [serialize_row(row) for row in cursor.fetchall()]
            repo = FactorPipelineRepository.from_environment()
            selected = context = None
            for task in tasks:
                if (task["pipeline_version"] != PIPELINE_VERSION
                        or task["prompt_sha256"] != prompt_digest()):
                    continue
                candidate = repo.load_event_context(
                    task["news_id"], p2_run_id=task["p2_run_id"], connection=conn, lock=lock,
                )
                if self.matches_current(task, candidate):
                    selected, context = task, candidate
                    break
            if selected is None:
                return {**empty, "factor_analysis": {"status": "outdated" if tasks else "not_started"}}
            state = {"id": selected["id"], "status": selected["status"], "stage": selected["stage"],
                     "reason": selected["error_message"], "context_sha256": selected["context_sha256"]}
            result = {**empty, "factor_analysis": state, "task": selected, "context": context}
            if selected["status"] != "completed":
                return result
            with conn.cursor() as cursor:
                cursor.execute(
                    """SELECT id,result_json FROM task_runs WHERE task_name='factor_event_publication'
                       AND idempotency_key=%s AND status='completed'""" + suffix, (selected["task_key"],),
                )
                proof = serialize_row(cursor.fetchone())
                if not proof:
                    return {**empty, "factor_analysis": {**state, "status": "outdated"}}
                items = []
                for record in self.approved_records(proof):
                    cursor.execute(
                        """SELECT f.factor_id,d.standard_name AS name,d.category,d.stable_key,
                           f.event_id,f.impact_assessment_id AS impact_id,f.asset_scope,f.instrument_id,
                           f.target_metric,f.target_direction,f.market_effect,f.horizon,f.driver,
                           r.id AS review_id,r.program_checks_json,a.id AS application_id,
                           f.id AS extraction_id,f.evidence_ids_json,
                           d.version AS definition_version,a.application_status,a.research_eligible
                           FROM research_factor_event f
                           JOIN research_factor_definition d ON d.id=f.factor_id
                           JOIN research_factor_review_run r ON r.extraction_id=f.id
                           JOIN research_factor_application a ON a.factor_id=f.factor_id
                           JOIN research_event_impact i ON i.id=f.impact_assessment_id
                           WHERE f.id=%s AND r.id=%s AND a.id=%s AND d.status='active'
                           AND d.valid_to IS NULL AND a.application_status='eligible'
                           AND a.research_eligible=1 AND r.review_status='approved'
                           AND i.is_current=1 AND i.model_name=%s""" + suffix,
                        (record["extraction_id"], record["review_id"], record["application_id"],
                         selected["requested_model"]),
                    )
                    item = self.factor_item(cursor.fetchone(), selected["task_key"])
                    if item:
                        items.append(item)
            return {**result, "research_factors": items, "publication": proof}

    def news_result(self, news_id, *, source=None):
        result = source if source is not None else self.current_result(news_id)
        internal = {"extraction_id", "evidence_ids", "definition_version",
                    "application_status", "research_eligible"}
        return {"research_factors": [{k: v for k, v in item.items() if k not in internal}
                                     for item in result["research_factors"]],
                "factor_analysis": result["factor_analysis"]}
