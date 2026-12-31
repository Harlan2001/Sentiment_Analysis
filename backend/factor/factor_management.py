"""管理标准因子目录、按类别查询的结果和分析提示词使用的因子定义。"""

from collections import defaultdict
from datetime import datetime, timedelta

from backend.common.database import get_repo_connection


def get_factors_from_db() -> list[dict]:
    """读取因子及其新闻活跃度、方向和近七天趋势。

    按近三十天的关联次数划分活跃度，未关联新闻的因子始终归为低活跃。
    """
    now = datetime.now()
    cutoff_7d = (now - timedelta(days=7)).strftime("%Y-%m-%d %H:%M:%S")
    cutoff_30d = (now - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
    cutoff_365d = (now - timedelta(days=365)).strftime("%Y-%m-%d %H:%M:%S")
    with get_repo_connection() as conn, conn.cursor() as cursor:
        cursor.execute(
            """
            SELECT f.id, f.code, f.name, f.category, f.factor_type,
                   COUNT(nf.factor_id) AS news_count,
                   SUM(CASE WHEN nf.pub_time >= %s THEN 1 ELSE 0 END) AS activity_7d,
                   SUM(CASE WHEN nf.pub_time >= %s THEN 1 ELSE 0 END) AS activity_30d,
                   SUM(CASE WHEN nf.pub_time >= %s THEN 1 ELSE 0 END) AS activity_365d,
                   SUM(CASE WHEN nf.pub_time >= %s AND LOWER(COALESCE(nf.direction, ''))
                       IN ('positive', 'bullish', '利多', '利好', '涨') THEN 1 ELSE 0 END) AS positive_count,
                   SUM(CASE WHEN nf.pub_time >= %s AND LOWER(COALESCE(nf.direction, ''))
                       IN ('negative', 'bearish', '利空', '跌') THEN 1 ELSE 0 END) AS negative_count,
                   SUM(CASE WHEN nf.pub_time >= %s AND LOWER(COALESCE(nf.direction, ''))
                       NOT IN ('positive', 'bullish', '利多', '利好', '涨', 'negative', 'bearish', '利空', '跌')
                       THEN 1 ELSE 0 END) AS neutral_count,
                   MAX(nf.pub_time) AS latest_event_at
            FROM factor f
            LEFT JOIN news_factor nf ON nf.factor_id = f.id
            GROUP BY f.id, f.code, f.name, f.category, f.factor_type
            ORDER BY f.category, f.code
            """,
            (cutoff_7d, cutoff_30d, cutoff_365d, cutoff_30d, cutoff_30d, cutoff_30d),
        )
        rows = list(cursor.fetchall())
        if not rows:
            return []
        cursor.execute(
            """SELECT factor_id, DATE(pub_time) AS event_date, COUNT(*) AS event_count
               FROM news_factor
               WHERE pub_time >= %s
               GROUP BY factor_id, DATE(pub_time)""",
            ((now - timedelta(days=6)).strftime("%Y-%m-%d 00:00:00"),),
        )
        daily_rows = cursor.fetchall()

    # 聚合运算不再占用数据库连接。每日统计只保留有新闻的日期，展示时补零。
    daily_by_factor = defaultdict(dict)
    for day in daily_rows:
        daily_by_factor[day["factor_id"]][day["event_date"]] = day["event_count"]

    trend_dates = [now.date() - timedelta(days=i) for i in range(6, -1, -1)]
    activities = sorted(int(row["activity_30d"]) for row in rows)
    medium_cutoff = activities[len(rows) // 3]
    high_cutoff = activities[len(rows) * 2 // 3]
    for row in rows:
        # MySQL 的 SUM 返回十进制数，接口中的次数统一使用整数。
        for field in (
            "activity_7d",
            "activity_30d",
            "activity_365d",
            "positive_count",
            "negative_count",
            "neutral_count",
        ):
            row[field] = int(row[field])
        activity = row["recent_news_count"] = row["activity_30d"]
        net = row["positive_count"] - row["negative_count"]
        row["current_direction"] = "利多" if net > 0 else "利空" if net < 0 else "中性"
        # 没有关联新闻时，即使所有分位点都为零也应归为低活跃。
        if activity == 0 or activity < medium_cutoff:
            row["heat_level"] = "低"
        else:
            row["heat_level"] = "高" if activity >= high_cutoff else "中"
        daily = daily_by_factor[row["id"]]
        row["trend_7d"] = [daily.get(day, 0) for day in trend_dates]
        latest = row["latest_event_at"]
        row["latest_event_at"] = latest.strftime("%Y-%m-%d %H:%M:%S") if latest else None
    return rows


def get_factors_paged(page: int = 1, page_size: int = 20) -> dict:
    """分页返回因子目录与总数，供列表首屏展示。"""
    page = max(1, page)
    page_size = max(1, min(page_size, 100))
    offset = (page - 1) * page_size
    with get_repo_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) AS total FROM factor")
        total = cursor.fetchone()["total"] or 0
        cursor.execute(
            """SELECT id, code, name, category, factor_type
               FROM factor
               ORDER BY category, code
               LIMIT %s OFFSET %s""",
            (page_size, offset),
        )
        rows = list(cursor.fetchall())
    return {"factors": rows, "total": total, "page": page, "page_size": page_size}


def get_factor_prompt_text() -> str:
    """只读标准因子的基础字段，按类别和类型分组，保持提示词中的代码顺序稳定。"""
    with get_repo_connection() as conn, conn.cursor() as cursor:
        cursor.execute(
            "SELECT code, name, category, factor_type FROM factor ORDER BY category, code"
        )
        rows = cursor.fetchall()
    categorized = defaultdict(list)
    for f in rows:
        categorized[f["category"]].append((f["code"], f["name"], f["factor_type"]))

    lines = []
    for category, factors in categorized.items():
        lines.append(f"\n【{category}】")
        quant = [f"{c}({n})" for c, n, t in factors if t == "quantitative"]
        concept = [f"{c}({n})" for c, n, t in factors if t == "conceptual"]
        if quant:
            lines.append(f"  Quantitative（量化）: {', '.join(quant)}")
        if concept:
            lines.append(f"  Conceptual（非量化）: {', '.join(concept)}")
    return "\n".join(lines)
