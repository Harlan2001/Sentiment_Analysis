"""查询新闻正文和发布日期，按模型、时间窗口和游标筛选待分析记录。"""

from typing import Any, Dict, List, Optional

from backend.analysis.batch_policy import NEWS_FLOOR, NewsCursor, batch_datetime
from backend.common.database import build_in_placeholders, execute_query, get_db_connection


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
        """按发布时间和编号倒序翻页。补跑只选缺少指定模型结果的新闻。"""
        from backend.config.config import get_default_analysis_model_name

        if mode not in {"model_missing", "force_rerun"}:
            raise ValueError(f"不支持的 mode: {mode}")
        if limit is None or limit <= 0:
            raise ValueError("选数必须提供正数上限")
        selected_model = model_name or get_default_analysis_model_name()
        start = max(batch_datetime(start_time), NEWS_FLOOR) if start_time else NEWS_FLOOR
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

        where_clause = " AND ".join(conditions)

        sql = f"""
            SELECT n.id, n.pub_time
            FROM news n
            WHERE {where_clause}
            ORDER BY n.pub_time DESC, n.id DESC
            LIMIT %s
        """
        with get_db_connection() as conn, conn.cursor() as cur:
            cur.execute("START TRANSACTION READ ONLY")
            cur.execute(sql, (*params, limit))
            return [{"news_id": nid, "pub_time": dt} for nid, dt in cur.fetchall()]

    @staticmethod
    def get_analysis_exists(news_id: int, model: str) -> bool:
        """核对指定模型是否已经落库，恢复中断批次时据此判断上一条是否成功。"""
        return execute_query(
            "SELECT 1 FROM analysis WHERE news_id = %s AND model = %s",
            (news_id, model),
            one=True,
        ) is not None

    @staticmethod
    def get_news_by_id(news_id: int) -> Optional[Dict]:
        """读取单条新闻及其本地发布日期。"""
        row = execute_query(
            "SELECT id, title, content, DATE(pub_time) FROM news WHERE id = %s",
            (news_id,),
            one=True,
        )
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

        rows = execute_query(
            f"""SELECT DISTINCT DATE(pub_time) AS news_date
                FROM news WHERE {" AND ".join(conditions)}
                ORDER BY news_date""",
            tuple(params),
        )
        return [day.isoformat() for (day,) in rows]
