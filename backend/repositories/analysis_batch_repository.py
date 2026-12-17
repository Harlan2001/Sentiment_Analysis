"""Checkpoint ledger in existing task_runs, with connection-owned advisory locks.

No schema migration. Mutating entrypoints currently require an explicit *_test
database; production rollout and legacy-task repair need a separate release.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from backend.analysis.batch_policy import BatchPolicy, initial_checkpoint
from backend.common.task_logging import add_task_event
from backend.repositories.base import BaseRepository, ExecutionLeaseError


class BatchBusy(RuntimeError):
    pass


def decode(value: str | dict | None) -> dict:
    return json.loads(value) if isinstance(value, str) else value or {}


def lock_name(database: str, resource: str) -> str:
    return "analysis:" + hashlib.sha256(f"{database}:{resource}".encode()).hexdigest()[:48]


@dataclass
class BatchSession:
    connection: Any
    lock: str
    run_id: int
    token: str
    state: dict
    replayed: bool = False


class AnalysisBatchRepository(BaseRepository):
    task_name = "analysis_batch"
    key_prefix = "analysis-batch:"

    @staticmethod
    def require_test(conn) -> str:
        with conn.cursor() as cur:
            cur.execute("SELECT DATABASE() AS db")
            name = cur.fetchone()["db"]
        if not name or not name.endswith("_test"):
            raise ValueError("T04 执行/恢复仅允许明确的 *_test，生产只允许 dry-run")
        return name

    @contextmanager
    def locked(self, resource: str):
        with self._connection() as conn:
            database = self.require_test(conn)
            name = lock_name(database, resource)
            with conn.cursor() as cur:
                cur.execute("SELECT GET_LOCK(%s, 0) AS acquired", (name,))
                acquired = cur.fetchone()["acquired"] == 1
            conn.commit()
            if not acquired:
                raise BatchBusy("相同任务或新闻/模型已有活动执行器")
            try:
                yield conn, name
            finally:
                conn.rollback()
                with conn.cursor() as cur:
                    cur.execute("SELECT RELEASE_LOCK(%s) AS released", (name,))
                conn.commit()

    def read_job(self, key: str) -> dict | None:
        with self._connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM task_runs WHERE idempotency_key=%s AND task_name=%s",
                            (self.key_prefix + key, self.task_name))
                return cur.fetchone()

    def open(self, conn, name: str, key: str, policy: BatchPolicy, *, resume: bool,
             lease_seconds: int) -> BatchSession:
        with conn.cursor() as cur:
            cur.execute("SELECT UNIX_TIMESTAMP() AS epoch")
            epoch = int(cur.fetchone()["epoch"])
            cur.execute("SELECT * FROM task_runs WHERE idempotency_key=%s", (self.key_prefix + key,))
            row = cur.fetchone()
            token = str(uuid.uuid4())
            if row:
                payload = decode(row["payload_json"])
                if row["task_name"] != self.task_name or payload.get("fingerprint") != policy.fingerprint:
                    raise ValueError("幂等键对应的模型、窗口或门控参数不同")
                state = decode(row["result_json"])
                if row["status"] in {"completed", "completed_with_errors"}:
                    return BatchSession(conn, name, row["id"], token, state, True)
                if not resume:
                    raise ValueError("已有断点，须显式 resume，不能重置计数和费用")
                if row["status"] == "running" and payload.get("_batch_lease", {}).get("expires_at", epoch + 1) > epoch:
                    raise BatchBusy("租约仍有效，拒绝接管")
                run_id = int(row["id"])
            else:
                if resume:
                    raise ValueError("恢复键不存在")
                payload = {"version": 1, "policy": policy.to_dict(), "fingerprint": policy.fingerprint}
                state = initial_checkpoint(policy)
                cur.execute("INSERT INTO task_runs (task_name,task_type,idempotency_key,status,payload_json,result_json) VALUES (%s,%s,%s,'running',%s,%s)",
                            (self.task_name, policy.mode, self.key_prefix + key, json.dumps(payload), json.dumps(state)))
                run_id = cur.lastrowid
            payload["_batch_lease"] = {"token": token, "lock_name": name, "expires_at": epoch + lease_seconds}
            payload["stop_requested"] = False
            cur.execute("UPDATE task_runs SET status='running',payload_json=%s,error_message=NULL,finished_at=NULL,updated_at=NOW() WHERE id=%s",
                        (json.dumps(payload), run_id))
            add_task_event(conn, run_id, "batch_resumed" if row else "batch_started", "有界新闻分析批次", status="running")
        conn.commit()
        return BatchSession(conn, name, run_id, token, state)

    def stop_requested(self, session: BatchSession) -> bool:
        with session.connection.cursor() as cur:
            cur.execute("SELECT payload_json FROM task_runs WHERE id=%s", (session.run_id,))
            payload = decode(cur.fetchone()["payload_json"])
        session.connection.commit()
        return bool(payload.get("stop_requested"))

    def save(self, session: BatchSession, *, lease_seconds: int, status: str = "running",
             event: dict | None = None):
        conn = session.connection
        with conn.cursor() as cur:
            cur.execute("SELECT IS_USED_LOCK(%s)=CONNECTION_ID() AS owned", (session.lock,))
            if not cur.fetchone()["owned"]:
                raise ExecutionLeaseError("执行器数据库会话已失去锁，禁止继续调用或提交")
            cur.execute("SELECT UNIX_TIMESTAMP() AS epoch")
            epoch = int(cur.fetchone()["epoch"])
            cur.execute("""UPDATE task_runs SET status=%s,result_json=%s,
                        payload_json=JSON_SET(payload_json,'$._batch_lease.expires_at',%s),
                        total_count=%s,processed_count=%s,updated_at=NOW(),
                        finished_at=IF(%s='running',NULL,NOW())
                        WHERE id=%s AND status='running'
                        AND JSON_UNQUOTE(JSON_EXTRACT(payload_json,'$._batch_lease.token'))=%s""",
                        (status, json.dumps(session.state), epoch + lease_seconds,
                         session.state["processed_news"], session.state["processed_news"], status,
                         session.run_id, session.token))
            # MySQL may report 0 for an unchanged heartbeat in the same second.
            cur.execute("SELECT status,JSON_UNQUOTE(JSON_EXTRACT(payload_json,'$._batch_lease.token')) AS token FROM task_runs WHERE id=%s",
                        (session.run_id,))
            row = cur.fetchone()
            if not row or row["token"] != session.token or row["status"] != status:
                raise ExecutionLeaseError("断点提交的租约已失效")
            if event:
                add_task_event(conn, session.run_id, "news_processed", "单条分析状态已记录",
                               news_id=event["news_id"], status=event["status"], payload=event)
        conn.commit()

    def request_stop(self, key: str) -> bool:
        with self._connection() as conn:
            self.require_test(conn)
            with conn.cursor() as cur:
                count = cur.execute("UPDATE task_runs SET payload_json=JSON_SET(payload_json,'$.stop_requested',true) WHERE idempotency_key=%s AND task_name=%s AND status='running'",
                                    (self.key_prefix + key, self.task_name))
            conn.commit()
            return count == 1

    def _recover(self, run_id: int, *, dry_run: bool = True, inactive_evidence: str | None = None,
                 recovery_owner_id: int | None = None) -> dict:
        """Legacy age alone is never executor evidence. No deletion, no auto retry."""
        with self._connection() as conn:
            if not dry_run:
                self.require_test(conn)
            with conn.cursor() as cur:
                cur.execute("SELECT *,UNIX_TIMESTAMP() AS epoch,updated_at < DATE_SUB(NOW(),INTERVAL 24 HOUR) AS stale FROM task_runs WHERE id=%s", (run_id,))
                row = cur.fetchone()
                if not row or row["task_name"] not in {self.task_name, "analysis_trigger"}:
                    return {"run_id": run_id, "eligible": False, "reason": "not_analysis_batch"}
                payload = decode(row["payload_json"])
                lease = payload.get("_batch_lease", {})
                if row["task_name"] == self.task_name:
                    cur.execute("SELECT IS_USED_LOCK(%s) AS owner", (lease.get("lock_name", ""),))
                    owner = cur.fetchone()["owner"]
                    eligible = bool(lease.get("token")) and lease.get("expires_at", row["epoch"] + 1) <= row["epoch"] and (owner is None if dry_run else owner == recovery_owner_id)
                    reason = "expired_lease_without_executor" if eligible else "lease_valid_or_executor_active"
                else:
                    eligible = bool(row["stale"] and inactive_evidence and inactive_evidence.strip())
                    reason = "confirmed_inactive_legacy" if eligible else "legacy_requires_executor_evidence"
                eligible = eligible and row["status"] == "running"
                outcome = {"run_id": run_id, "eligible": eligible, "reason": reason, "dry_run": dry_run}
                if dry_run or not eligible:
                    return outcome
                # Compare original heartbeat/payload/status; concurrent restart cannot be overwritten.
                cur.execute("""UPDATE task_runs SET status='failed',finished_at=NOW(),
                            error_message=%s WHERE id=%s AND status='running'
                            AND updated_at=%s AND payload_json <=> %s""",
                            ("执行器恢复核验：" + (inactive_evidence or reason)[:500], run_id,
                             row["updated_at"], row["payload_json"]))
                changed = cur.rowcount == 1
                if changed:
                    add_task_event(conn, run_id, "batch_recovered", reason, status="failed",
                                   payload={"inactive_evidence": inactive_evidence, "retained_checkpoint": True})
            conn.commit()
            outcome["recovered"] = changed
            return outcome

    def recover(self, run_id: int, *, dry_run: bool = True, inactive_evidence: str | None = None) -> dict:
        if dry_run:
            return self._recover(run_id, dry_run=True, inactive_evidence=inactive_evidence)
        # Hold the same executor lock throughout the recovery decision and CAS.
        with self._connection() as conn:
            self.require_test(conn)
            with conn.cursor() as cur:
                cur.execute("SELECT task_name,idempotency_key FROM task_runs WHERE id=%s", (run_id,))
                row = cur.fetchone()
            conn.commit()
        if not row or row["task_name"] not in {self.task_name, "analysis_trigger"}:
            return {"run_id": run_id, "eligible": False, "reason": "not_analysis_batch"}
        resource = ("batch:" + row["idempotency_key"].removeprefix(self.key_prefix)) if row["task_name"] == self.task_name else f"legacy:{run_id}"
        try:
            with self.locked(resource) as (owner, _name):
                with owner.cursor() as cur:
                    cur.execute("SELECT CONNECTION_ID() AS id")
                    recovery_owner_id = cur.fetchone()["id"]
                owner.commit()
                return self._recover(run_id, dry_run=False, inactive_evidence=inactive_evidence,
                                     recovery_owner_id=recovery_owner_id)
        except BatchBusy:
            return {"run_id": run_id, "eligible": False, "reason": "executor_active"}
