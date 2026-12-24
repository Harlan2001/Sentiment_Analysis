"""Fenced automatic-news execution on existing task_runs; no schema creation."""

from __future__ import annotations

import hashlib
import json
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from backend.analysis.news_auto_policy import AutoNewsSettings, in_window, news_window
from backend.common.llm_budget import BatchStopped
from backend.repositories.base import BaseRepository, ExecutionLeaseError

ITEM = "news_auto_item_v1"
PREFIX = "news-auto-item:v1:"
CONTROL = "news-auto-control:v1"
BUDGET = "news-auto-budget:v1:"


class AutoNewsBusy(RuntimeError):
    pass


@dataclass
class AutoSession:
    connection: Any
    lock: str
    owner: int


@dataclass
class AutoItem:
    run_id: int
    news_id: int
    token: str
    published: datetime
    state: dict = field(default_factory=lambda: {
        "reserved_cost_cny": "0", "requests": 0, "usage_reports": 0,
        "known_cost_cny": "0", "usage_unknown": False,
    })
    stop_code: str | None = None


class NewsAutoRepository(BaseRepository):
    def __init__(self, settings: AutoNewsSettings):
        self.settings = settings

    def guard_target(self, conn) -> None:
        self.settings.validate()
        with conn.cursor() as q:
            q.execute("SELECT DATABASE() AS db,@@server_uuid AS uuid")
            identity = q.fetchone()
            if (identity["db"], identity["uuid"]) != (
                self.settings.expected_database, self.settings.expected_uuid,
            ):
                raise ValueError("自动处理数据库身份不匹配")
            q.execute(
                "SELECT DATA_TYPE,IS_NULLABLE FROM information_schema.columns "
                "WHERE table_schema=DATABASE() AND table_name='llm_usage_log' "
                "AND column_name='audit_json'"
            )
            column = q.fetchone()
            if column != {"DATA_TYPE": "json", "IS_NULLABLE": "YES"}:
                raise ValueError("自动处理所需审计字段尚未就绪")
        conn.commit()

    @contextmanager
    def session(self):
        with self._connection() as conn:
            self.guard_target(conn)
            name = "news-auto:" + hashlib.sha256(self.settings.expected_database.encode()).hexdigest()[:48]
            with conn.cursor() as q:
                q.execute("SELECT GET_LOCK(%s,0) AS acquired,CONNECTION_ID() AS owner", (name,))
                row = q.fetchone()
            conn.commit()
            if row["acquired"] != 1:
                raise AutoNewsBusy("其他自动处理实例正在运行")
            session = AutoSession(conn, name, row["owner"])
            try:
                yield session
            finally:
                conn.rollback()
                with conn.cursor() as q:
                    q.execute("SELECT RELEASE_LOCK(%s)", (name,))
                conn.commit()

    @staticmethod
    def verify(session: AutoSession) -> None:
        with session.connection.cursor() as q:
            q.execute("SELECT IS_USED_LOCK(%s)=CONNECTION_ID() AS owned", (session.lock,))
            if q.fetchone()["owned"] != 1:
                raise ExecutionLeaseError("自动处理执行权已失效")

    @staticmethod
    def control(conn, now: datetime) -> dict:
        with conn.cursor() as q:
            q.execute("SELECT result_json FROM task_runs WHERE idempotency_key=%s", (CONTROL,))
            row = q.fetchone()
        state = json.loads(row["result_json"]) if row else {"paused": False}
        if state.get("reason") == "daily_budget" and state.get("until"):
            if now >= datetime.fromisoformat(state["until"]):
                return {"paused": False}
        return state

    @staticmethod
    def set_control(conn, *, paused: bool, reason: str = "manual", until: datetime | None = None):
        state = {"paused": paused, "reason": reason, "until": str(until) if until else None}
        with conn.cursor() as q:
            q.execute(
                "INSERT INTO task_runs (task_name,task_type,idempotency_key,status,result_json) "
                "VALUES ('news_auto_control','news_auto',%s,%s,%s) "
                "ON DUPLICATE KEY UPDATE status=VALUES(status),result_json=VALUES(result_json)",
                (CONTROL, "paused" if paused else "completed", json.dumps(state)),
            )

    def change_pause(self, paused: bool) -> None:
        with self._connection() as conn:
            self.guard_target(conn)
            self.set_control(conn, paused=paused)
            conn.commit()

    def candidates(self, session: AutoSession, now: datetime) -> list[dict]:
        self.verify(session)
        start, end = news_window(now)
        with session.connection.cursor() as q:
            q.execute(
                "SELECT n.id AS news_id,n.pub_time FROM news n "
                "WHERE n.pub_time >= %s AND n.pub_time <= %s "
                "AND n.content IS NOT NULL AND TRIM(n.content)<>'' "
                "AND NOT EXISTS(SELECT 1 FROM analysis a WHERE a.news_id=n.id AND a.model=%s) "
                "AND NOT EXISTS(SELECT 1 FROM task_runs t "
                "WHERE t.idempotency_key=CONCAT(%s,CAST(n.id AS CHAR)) AND t.status<>'deferred') "
                "ORDER BY n.created_at DESC,n.pub_time DESC,n.id DESC LIMIT %s",
                (start, end, self.settings.model, PREFIX+self.settings.model+":", self.settings.batch_size),
            )
            rows = q.fetchall()
        session.connection.commit()
        return rows

    def claim(self, session: AutoSession, news_id: int, now: datetime) -> AutoItem | None:
        self.verify(session)
        conn = session.connection
        with conn.cursor() as q:
            q.execute("SELECT pub_time FROM news WHERE id=%s FOR UPDATE", (news_id,))
            row = q.fetchone()
            if not row or not in_window(row["pub_time"], now):
                conn.rollback()
                return None
            q.execute("SELECT id FROM analysis WHERE news_id=%s AND model=%s LIMIT 1",
                      (news_id, self.settings.model))
            if q.fetchone():
                conn.rollback()
                return None
            key = PREFIX+self.settings.model+":"+str(news_id)
            q.execute("SELECT id,status,result_json FROM task_runs WHERE idempotency_key=%s FOR UPDATE", (key,))
            old = q.fetchone()
            if old and (old["status"] != "deferred" or json.loads(old["result_json"])["requests"] != 0):
                conn.rollback()
                return None
            token = str(uuid.uuid4())
            item = AutoItem(old["id"] if old else 0, news_id, token, row["pub_time"])
            payload = {"news_id": news_id, "model": self.settings.model, "token": token,
                       "pub_time": str(row["pub_time"]), "price_version": self.settings.price_version}
            if old:
                q.execute("UPDATE task_runs SET status='running',payload_json=%s,result_json=%s,"
                          "finished_at=NULL WHERE id=%s",
                          (json.dumps(payload), json.dumps(item.state), old["id"]))
            else:
                q.execute("INSERT INTO task_runs(task_name,task_type,idempotency_key,status,"
                          "payload_json,result_json,total_count) VALUES(%s,'news_auto',%s,'running',%s,%s,1)",
                          (ITEM, key, json.dumps(payload), json.dumps(item.state)))
                item.run_id = q.lastrowid
        conn.commit()
        return item

    @staticmethod
    def verify_item(conn, item: AutoItem) -> None:
        with conn.cursor() as q:
            q.execute("SELECT status,payload_json FROM task_runs WHERE id=%s FOR UPDATE", (item.run_id,))
            row = q.fetchone()
            if not row or row["status"] != "running" or json.loads(row["payload_json"])["token"] != item.token:
                raise ExecutionLeaseError("自动处理任务已失去执行权")

    @staticmethod
    def save_state(conn, item: AutoItem) -> None:
        with conn.cursor() as q:
            q.execute("UPDATE task_runs SET result_json=%s WHERE id=%s",
                      (json.dumps(item.state), item.run_id))

    def reserve(self, session: AutoSession, item: AutoItem, amount: Decimal, now: datetime) -> None:
        self.verify(session)
        conn = session.connection
        self.verify_item(conn, item)
        state = self.control(conn, now)
        with conn.cursor() as q:
            q.execute("SELECT pub_time FROM news WHERE id=%s", (item.news_id,))
            row = q.fetchone()
        if not row or row["pub_time"] != item.published or not in_window(row["pub_time"], now):
            item.stop_code = "outside_window"
            conn.rollback()
            raise BatchStopped("新闻已不在最近三个月范围内")
        if state.get("paused"):
            item.stop_code = "paused"
            conn.rollback()
            raise BatchStopped("自动处理已暂停")
        if not amount.is_finite() or amount <= 0:
            raise ValueError("请求费用上界无效")
        key = BUDGET + now.date().isoformat()
        with conn.cursor() as q:
            q.execute("INSERT IGNORE INTO task_runs(task_name,task_type,idempotency_key,status,result_json) "
                      "VALUES('news_auto_budget','news_auto',%s,'running',%s)",
                      (key, json.dumps({"reserved_cost_cny": "0", "requests": 0})))
            q.execute("SELECT id,result_json FROM task_runs WHERE idempotency_key=%s FOR UPDATE", (key,))
            budget_row = q.fetchone()
            budget = json.loads(budget_row["result_json"])
            total = Decimal(budget["reserved_cost_cny"])
            if not total.is_finite() or total < 0:
                raise ValueError("费用台账无效，已停止自动处理")
            if total + amount > Decimal(self.settings.daily_budget):
                conn.rollback()
                item.stop_code = "daily_budget"
                raise BatchStopped("达到每日费用上限")
            budget.update(reserved_cost_cny=str(total+amount), requests=budget["requests"]+1)
            q.execute("UPDATE task_runs SET result_json=%s WHERE id=%s",
                      (json.dumps(budget), budget_row["id"]))
        item.state["reserved_cost_cny"] = str(Decimal(item.state["reserved_cost_cny"])+amount)
        item.state["requests"] += 1
        self.save_state(conn, item)
        conn.commit()  # Durable reservation precedes every actual network attempt.

    def observe(self, session: AutoSession, item: AutoItem, usage: dict) -> None:
        self.verify(session)
        conn = session.connection
        self.verify_item(conn, item)
        item.state["usage_reports"] += 1
        if not usage["usage_available"]:
            item.state["usage_unknown"] = True
        else:
            item.state["known_cost_cny"] = str(Decimal(item.state["known_cost_cny"])
                                                + Decimal(usage["cost_estimate_cny"]))
        if usage["bound_exceeded"]:
            item.stop_code = "billing_mismatch"
        self.save_state(conn, item)
        conn.commit()

    def finish(self, session: AutoSession, item: AutoItem, status: str, now: datetime) -> None:
        self.verify(session)
        conn = session.connection
        self.verify_item(conn, item)
        code = item.stop_code
        if code in {"paused", "daily_budget"} and item.state["requests"] == 0:
            status = "deferred"
        elif code == "outside_window":
            status = "skipped" if item.state["requests"] == 0 else "interrupted"
        elif status not in {"success", "skipped"}:
            status = "failed"
        else:
            status = "completed"
        item.state["stop_reason"] = code
        if item.state["requests"] > item.state["usage_reports"]:
            item.state["usage_unknown"] = True
        self.save_state(conn, item)
        with conn.cursor() as q:
            q.execute("UPDATE task_runs SET status=%s,processed_count=1,finished_at=NOW() WHERE id=%s",
                      (status, item.run_id))
        if code == "daily_budget":
            tomorrow = (now+timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
            self.set_control(conn, paused=True, reason=code, until=tomorrow)
        elif status in {"failed", "interrupted"} and code != "outside_window":
            self.set_control(conn, paused=True, reason="analysis_failed")
        conn.commit()

    def interrupt_orphans(self, session: AutoSession) -> int:
        """The held global executor lock proves no other owner can finish these items."""
        self.verify(session)
        with session.connection.cursor() as q:
            q.execute("UPDATE task_runs SET status='interrupted',finished_at=NOW() "
                      "WHERE task_name=%s AND status='running'", (ITEM,))
            count = q.rowcount
        if count:
            self.set_control(session.connection, paused=True, reason="interrupted")
        session.connection.commit()
        return count

    def fence_effect(self, conn, session: AutoSession, item: AutoItem, now: datetime) -> None:
        """Fence the legacy analysis transaction using the owned task row and named lock."""
        with conn.cursor() as q:
            q.execute("SELECT DATABASE(),@@server_uuid")
            if q.fetchone() != (self.settings.expected_database, self.settings.expected_uuid):
                raise ExecutionLeaseError("分析结果数据库身份不匹配")
            q.execute("SELECT status,payload_json FROM task_runs WHERE id=%s FOR UPDATE", (item.run_id,))
            row = q.fetchone()
            if not row or row[0] != "running" or json.loads(row[1])["token"] != item.token:
                raise ExecutionLeaseError("分析结果提交的执行权已失效")
            q.execute("SELECT IS_USED_LOCK(%s)", (session.lock,))
            if q.fetchone()[0] != session.owner:
                raise ExecutionLeaseError("分析结果提交的实例锁已失效")
            q.execute("SELECT pub_time FROM news WHERE id=%s FOR UPDATE", (item.news_id,))
            row = q.fetchone()
            if not row or row[0] != item.published or not in_window(row[0], now):
                raise ValueError("分析结果已超出三个月范围，禁止提交")

    def snapshot(self, now: datetime) -> dict:
        with self._connection() as conn:
            self.guard_target(conn)
            control = self.control(conn, now)
            with conn.cursor() as q:
                q.execute("SELECT status,COUNT(*) AS count FROM task_runs WHERE task_name=%s GROUP BY status", (ITEM,))
                counts = {r["status"]: r["count"] for r in q.fetchall()}
                q.execute("SELECT result_json FROM task_runs WHERE idempotency_key=%s",
                          (BUDGET+now.date().isoformat(),))
                row = q.fetchone()
            budget = json.loads(row["result_json"]) if row else {"reserved_cost_cny": "0", "requests": 0}
            return {"control": control, "counts": counts, "budget": budget}
