"""按新闻编号查询最近的图谱增强任务，返回进度及结构化提取结果。"""

from __future__ import annotations

import json

from fastapi import APIRouter

from backend.common.api_response import ok
from backend.common.database import get_db_connection
from backend.config.config import API_PREFIX

router = APIRouter(prefix=f"{API_PREFIX}/graph-augment", tags=["graph-augment"])


# 只返回指定新闻最近一次图谱任务，尚无任务时保持查询结果为空。
@router.get("/job-by-news/{news_id}")
def get_graph_augment_by_news(news_id: int):
    with get_db_connection() as conn:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT id, news_id, run_id, status, stage, result_json,
                   extract_json, created_at, updated_at
            FROM graph_augment_jobs
            WHERE news_id = %s
            ORDER BY created_at DESC
            LIMIT 1
            """,
            (news_id,),
        )
        result = cur.fetchone()

    if not result:
        return ok({"job": None})

    return ok({
        "job": {
            "id": result[0],
            "news_id": result[1],
            "run_id": result[2],
            "status": result[3],
            "stage": result[4],
            "result_json": json.loads(result[5]) if result[5] else None,
            "extract_json": json.loads(result[6]) if result[6] else None,
            "created_at": result[7].isoformat() if result[7] else None,
            "updated_at": result[8].isoformat() if result[8] else None,
        }
    })
