"""写入后台任务的运行记录、进度事件和最终状态。"""

from __future__ import annotations

import json
from typing import Any, Optional

from backend.common.redaction import redact_for_log, redact_text


def start_task_run(
    conn: Any,
    task_name: str,
    task_type: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    payload: Optional[Any] = None,
) -> int:
    """创建运行中的任务记录，返回供后续事件关联的任务编号。"""
    payload_json = (
        json.dumps(redact_for_log(payload), ensure_ascii=False) if payload is not None else None
    )

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO task_runs
            (task_name, task_type, idempotency_key, status, payload_json, started_at, created_at, updated_at)
            VALUES (%s, %s, %s, 'running', %s, NOW(), NOW(), NOW())
            """,
            (task_name, task_type, idempotency_key, payload_json),
        )
        return cur.lastrowid


def finish_task_run(
    conn: Any,
    task_run_id: int,
    status: str,
    total_count: int = 0,
    processed_count: int = 0,
    result: Optional[Any] = None,
    error_message: Optional[str] = None,
) -> None:
    """记录任务的终态、处理数量和结果摘要。"""
    result_json = json.dumps(redact_for_log(result), ensure_ascii=False) if result is not None else None
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE task_runs
            SET status = %s,
                total_count = %s,
                processed_count = %s,
                result_json = %s,
                error_message = %s,
                finished_at = NOW(),
                updated_at = NOW()
            WHERE id = %s
            """,
            (
                status,
                total_count,
                processed_count,
                result_json,
                redact_text(error_message) if error_message else error_message,
                task_run_id,
            ),
        )


def add_task_event(
    conn: Any,
    task_run_id: int,
    event_type: str,
    message: str,
    news_id: Optional[int] = None,
    status: Optional[str] = None,
    payload: Optional[Any] = None,
) -> None:
    """为指定任务追加一条带状态与上下文的结构化事件。"""
    payload_json = (
        json.dumps(redact_for_log(payload), ensure_ascii=False) if payload is not None else None
    )
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO task_events
            (task_run_id, event_type, news_id, status, message, payload_json, created_at)
            VALUES (%s, %s, %s, %s, %s, %s, NOW())
            """,
            (task_run_id, event_type, news_id, status, redact_text(message), payload_json),
        )
