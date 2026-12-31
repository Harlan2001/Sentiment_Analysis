"""新闻 AI 分析结果与模型优先级查询。"""

import json
from datetime import datetime
from typing import Any, Dict, List

from backend.common.database import execute_query
from backend.common.datetime_util import safe_fmt_dt
from backend.config.config import ANALYSIS_MODEL_PRIORITY


class AnalysisQueries:
    """维护模型分析结果，按模型优先级选择每条新闻的展示结论。"""

    @staticmethod
    def save_analysis_result(
        news_id: int, analysis_result: dict[str, Any], model: str, conn: Any
    ) -> None:
        """同一新闻和模型重复分析时覆盖原结果，主表和因子关联由调用方一起提交。"""
        direction = analysis_result.get("direction", "中性")
        horizon = analysis_result.get("horizon", "短期")
        reason = analysis_result.get("reason", "")
        process = analysis_result.get("analysis_process")
        if isinstance(process, str):
            process_json = process
        elif process:
            process_json = json.dumps(process, ensure_ascii=False)
        else:
            process_json = None

        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO analysis
                (news_id, direction, horizon, reason, process_json, model, created_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON DUPLICATE KEY UPDATE
                    direction = VALUES(direction),
                    horizon = VALUES(horizon),
                    reason = VALUES(reason),
                    process_json = VALUES(process_json),
                    created_at = VALUES(created_at)
            """,
                (news_id, direction, horizon, reason, process_json, model, datetime.now()),
            )

    @staticmethod
    def get_news_analysis_by_date_range(
        start_date: str,
        end_date: str,
        limit: int = 30,
    ) -> List[Dict[str, Any]]:
        """按闭区间取最新新闻，每条仅展示优先级最高的模型结论。"""
        join_sql = AnalysisQueries.best_analysis_join()

        rows = execute_query(
            f"""
            SELECT n.title, n.content, DATE(n.pub_time) AS pub_date,
                   COALESCE(a.direction, '中性') AS direction,
                   COALESCE(a.horizon, '短期') AS horizon,
                   COALESCE(a.reason, '') AS reason,
                   a.model, n.id
            FROM news n
            {join_sql}
            WHERE DATE(n.pub_time) BETWEEN %s AND %s
            ORDER BY n.pub_time DESC
            LIMIT %s
            """,
            (start_date, end_date, limit),
        )
        return [
            {
                "title": title,
                "content": content or "",
                "pub_date": safe_fmt_dt(pub_date),
                "direction": direction,
                "horizon": horizon,
                "reason": reason or "",
                "model": model or "",
                "id": news_id,
            }
            for title, content, pub_date, direction, horizon, reason, model, news_id in rows
        ]

    @staticmethod
    def priority_case_sql() -> str:
        """将模型优先级转换为查询中 CASE 表达式的排序分支。"""
        return " ".join(
            f"WHEN '{model}' THEN {rank}" for rank, model in enumerate(ANALYSIS_MODEL_PRIORITY)
        )

    @staticmethod
    def best_analysis_join(join_type: str = "LEFT JOIN") -> str:
        """生成每条新闻只关联最优模型结果的 SQL 片段。

        使用配置中的优先级排序。左连接保留尚未分析的新闻，内连接只返回有分析结果的新闻。"""
        priority_cases = AnalysisQueries.priority_case_sql()
        return (
            f"{join_type} analysis a ON a.news_id = n.id"
            " AND a.model = ("
            "  SELECT a2.model FROM analysis a2"
            "  WHERE a2.news_id = n.id"
            f"  ORDER BY CASE a2.model {priority_cases} ELSE 999 END"
            "  LIMIT 1)"
        )
