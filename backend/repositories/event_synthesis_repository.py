"""保存事件综合研判任务及其结果，将任务进度与统一队列同步。"""

from contextlib import nullcontext
from datetime import timezone

from backend.common.task_logging import add_task_event, finish_task_run
from backend.repositories.base import BaseRepository, ExecutionLeaseError, serialize_row
from backend.repositories.factor_analysis_task_repository import FactorAnalysisTaskRepository
from backend.repositories.factor_pipeline_repository import encoded
from backend.task_execution.queue import AITaskQueue


class EventSynthesisRepository(BaseRepository):
    def load_source(self, p3_task_id=None, *, news_id=None, connection=None, lock=False):
        return FactorAnalysisTaskRepository.from_environment().current_result(
            news_id, task_id=p3_task_id, connection=connection, lock=lock,
        )

    def get_task(self, task_id, *, connection=None):
        return self._get("id=%s", task_id, connection)

    def get_by_key(self, key, *, connection=None):
        return self._get("task_key=%s", key, connection)

    def _get(self, condition, value, connection):
        with nullcontext(connection) if connection is not None else self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(f"SELECT * FROM research_event_synthesis_task WHERE {condition}",
                               (value,))
                return serialize_row(cursor.fetchone())

    def ensure_task(self, conn, source, settings, key):
        """按事件和输入版本复用研判任务，已变化的输入需要独立的任务记录。"""
        from backend.analysis.synthesis import input_digest

        context, p3 = source["context"], source["task"]
        with conn.cursor() as cursor:
            cursor.execute(
                """INSERT INTO research_event_synthesis_task
                   (task_key,news_id,event_id,p2_run_id,p3_task_id,owner_username,context_sha256,
                    requested_model,provider_model,pipeline_version,prompt_sha256,data_cutoff_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
                (key, context["news_id"], context["event"]["id"], context["p2_run_id"], p3["id"],
                 p3["owner_username"], input_digest(source), settings.model_name,
                 settings.provider_model, settings.pipeline_version, settings.prompt_sha256,
                 settings.as_of.astimezone(timezone.utc).replace(tzinfo=None)),
            )
            cursor.execute("SELECT * FROM research_event_synthesis_task WHERE task_key=%s FOR UPDATE",
                           (key,))
            task = serialize_row(cursor.fetchone())
        queued = False
        if task["status"] == "draft":
            queued = AITaskQueue.from_environment().enqueue(
                "event_synthesis", task["id"], allowed_statuses=("draft",), connection=conn,
            )
        return {**task, "status": "queued" if queued else task["status"], "enqueued": queued}

    def require_lease(self, conn, handle):
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT id FROM research_event_synthesis_task WHERE id=%s AND status='analyzing'
                   AND lease_token=%s AND active_run_id=%s AND lease_expires_at>NOW(6) FOR UPDATE""",
                (handle.domain_id, handle.lease_token, handle.run_id),
            )
            if cursor.fetchone() is None:
                raise ExecutionLeaseError("综合研判执行租约已失效")

    def record_input(self, handle, context):
        with self._connection() as conn:
            self.require_lease(conn, handle)
            with conn.cursor() as cursor:
                cursor.execute("UPDATE task_runs SET payload_json=%s WHERE id=%s",
                               (encoded({"task_type": "event_synthesis", "domain_id": handle.domain_id,
                                         "owner": handle.owner_username, "context": context}),
                                handle.run_id))
            conn.commit()

    def record_response(self, handle, raw):
        with self._connection() as conn:
            self.require_lease(conn, handle)
            add_task_event(conn, handle.run_id, "synthesizing", "综合研判响应已保存",
                           status="running", payload={"raw": raw})
            conn.commit()

    def _finish(self, conn, handle, status, result=None, reason=None):
        """先确认仍持有租约，再同步更新综合研判结果、任务运行状态与事件记录。"""
        self.require_lease(conn, handle)
        with conn.cursor() as cursor:
            cursor.execute(
                """UPDATE research_event_synthesis_task SET status=%s,stage=%s,error_message=%s,
                   result_json=%s,completed_at=NOW(6),lease_token=NULL,lease_expires_at=NULL,
                   active_run_id=NULL WHERE id=%s""",
                (status, status, reason, encoded(result) if result is not None else None,
                 handle.domain_id),
            )
        state = "succeeded" if status == "completed" else "skipped"
        finish_task_run(conn, handle.run_id, state, result=result or {"reason": reason})
        add_task_event(conn, handle.run_id, status, reason or "综合研判已保存", status=state)

    def skip(self, handle, reason):
        with self._connection() as conn:
            self._finish(conn, handle, "skipped", reason=reason)
            conn.commit()

    def complete_task(self, handle, source, settings, result):
        """核对当前执行租约后保存研判结果，防止迟到的旧任务覆盖新结果。"""
        from backend.analysis.synthesis import input_digest, source_reason

        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT id FROM research_public_event WHERE id=%s FOR UPDATE",
                               (source["context"]["event"]["id"],))
            current = self.load_source(source["task"]["id"], connection=conn, lock=True)
            reason = source_reason(current, settings)
            if reason or input_digest(current) != input_digest(source):
                reason = reason or "P2/P3 或因子研究资格已变化，本轮研判过期"
                self._finish(conn, handle, "skipped", reason=reason)
                result = {"reason": reason}
            else:
                self._finish(conn, handle, "completed", result)
            conn.commit()
            return result

    def news_result(self, news_id, *, model=None, source=None):
        """将新闻对应的当前输入与已保存研判比对，区分未开始、已过期和可展示的结果。"""
        from backend.analysis.synthesis import execution_settings, source_reason, task_key

        empty = {"multi_asset_synthesis": None, "synthesis_analysis": {"status": "not_started"}}
        with self._connection() as conn:
            source = source if source is not None else self.load_source(news_id=news_id, connection=conn)
            p3 = source.get("task")
            if p3 is None:
                return {**empty, "synthesis_analysis": source["factor_analysis"]}
            if model is not None and model != p3["requested_model"]:
                return empty
            settings = execution_settings(p3["requested_model"])
            reason = source_reason(source, settings)
            if reason:
                status = "upstream_failed" if p3["status"] == "failed" else "waiting_p3" if (
                    p3["status"] in {"draft", "queued", "analyzing"}) else "skipped"
                return {**empty, "synthesis_analysis": {"status": status, "reason": reason}}
            task = self.get_by_key(task_key(source, settings), connection=conn)
            if task is None:
                with conn.cursor() as cursor:
                    cursor.execute("SELECT id FROM research_event_synthesis_task WHERE p3_task_id=%s LIMIT 1",
                                   (p3["id"],))
                    previous = cursor.fetchone()
                return {**empty, "synthesis_analysis": {
                    "status": "outdated" if previous else "not_started",
                }}
            state = {"id": task["id"], "status": task["status"], "stage": task["stage"],
                     "reason": task["error_message"], "context_sha256": task["context_sha256"]}
            return {"multi_asset_synthesis": task["result_json"] if task["status"] == "completed" else None,
                    "synthesis_analysis": state}
