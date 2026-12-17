"""新闻表数据查询。"""

from typing import Any, Dict, List, Optional

from backend.analysis.batch_policy import NEWS_FLOOR, NewsCursor, batch_datetime
from backend.common.database import build_in_placeholders, get_db_connection


class NewsQueries:
    """新闻表查询。"""

    @staticmethod
    def get_pending_news_by_mode(
        mode: str,
        limit: Optional[int] = 100,
        start_time: Optional[str] = None,
        end_time: Optional[str] = None,
        news_ids: Optional[List[int]] = None,
        model_name: Optional[str] = None,
        cursor: Optional[NewsCursor] = None,
    ) -> List[Dict[str, Any]]:
        """根据执行模式获取待处理新闻。"""
        from backend.config.config import get_default_analysis_model_name

        if mode not in {"model_missing", "force_rerun"}:
            raise ValueError(f"不支持的 mode: {mode}")
        if limit is None or limit <= 0:
            raise ValueError("选数必须提供正数上限")
        selected_model = model_name or get_default_analysis_model_name()
        start = max(batch_datetime(start_time), NEWS_FLOOR) if start_time else NEWS_FLOOR
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("START TRANSACTION READ ONLY")
                conditions: List[str] = ["n.pub_time >= %s"]
                params: List[Any] = [start]

                if mode == "model_missing":
                    conditions.append(
                        "NOT EXISTS (SELECT 1 FROM analysis a WHERE a.news_id = n.id AND a.model = %s)"
                    )
                    params.append(selected_model)
                if end_time:
                    conditions.append("n.pub_time <= %s")
                    params.append(end_time)

                if cursor:
                    conditions.append("(n.pub_time < %s OR (n.pub_time = %s AND n.id < %s))")
                    params.extend([cursor.pub_time, cursor.pub_time, cursor.news_id])

                if news_ids:
                    conditions.append(f"n.id IN ({build_in_placeholders(news_ids)})")
                    params.extend(news_ids)

                where_clause = " AND ".join(conditions) if conditions else "1=1"

                sql = f"""
                    SELECT n.id, n.pub_time
                    FROM news n
                    WHERE {where_clause}
                    ORDER BY n.pub_time DESC, n.id DESC
                """
                if limit is not None:
                    sql += "\n                    LIMIT %s"
                    params.append(limit)

                cur.execute(sql, tuple(params))
                rows = cur.fetchall()
                return [{"news_id": r[0], "pub_time": r[1]} for r in rows]
    @staticmethod
    def get_news_by_id(news_id: int) -> Optional[Dict]:
        """从数据库获取新闻信息"""
        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT id, title, content, DATE(pub_time) as publish_date FROM news WHERE id = %s",
                    (news_id,),
                )
                row = cur.fetchone()

        if not row:
            return None

        return {
            "id": row[0],
            "title": row[1],
            "content": row[2],
            "publish_date": row[3],
        }
    @staticmethod
    def get_news_pub_dates_in_range(
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> List[str]:
        """按日期范围获取新闻发布日期去重列表（升序，闭区间）。"""
        conditions: List[str] = ["pub_time IS NOT NULL"]
        params: List[Any] = []

        if start_date:
            conditions.append("DATE(pub_time) >= %s")
            params.append(start_date)
        if end_date:
            conditions.append("DATE(pub_time) <= %s")
            params.append(end_date)

        where_clause = " AND ".join(conditions)

        with get_db_connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    SELECT DISTINCT DATE(pub_time) AS news_date
                    FROM news
                    WHERE {where_clause}
                    ORDER BY news_date ASC
                    """,
                    tuple(params),
                )
                rows = cur.fetchall()

        results: List[str] = []
        for row in rows:
            news_date = row[0]
            results.append(news_date.strftime("%Y-%m-%d"))
        return results
