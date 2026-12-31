"""使用新闻分析事务的游标读取标准因子，保存候选来源和新闻关联。"""

from datetime import datetime


def find_factor_id(cursor, code: str) -> int | None:
    """在当前事务中查找标准因子，也能读取本次分析刚加入的因子。"""
    cursor.execute("SELECT id FROM factor WHERE code=%s", (code,))
    row = cursor.fetchone()
    return row[0] if row else None


def register_factor(
    cursor, category: str | None, code: str, name: str, factor_type: str | None
) -> tuple[int, bool]:
    """在调用方事务中登记因子。并发插入同一代码时直接获得原编号，不覆盖已有定义。"""
    cursor.execute(
        """INSERT INTO factor (code, name, category, factor_type) VALUES (%s, %s, %s, %s)
           ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)""",
        (code, name, category, factor_type),
    )
    return cursor.lastrowid, cursor.rowcount == 1


def factor_catalog(cursor) -> tuple[tuple[str, str, str], ...]:
    """匹配时只读取用于编码的字段，避免对所有历史新闻做关联聚合。"""
    cursor.execute(
        """SELECT code, COALESCE(name, ''), COALESCE(category, '') FROM factor
            WHERE code IS NOT NULL ORDER BY category, code"""
    )
    return tuple(cursor.fetchall())


def save_discovery(cursor, news_id: int, factor: dict, model: str, match: str | None, score: float):
    """无论是否接纳候选，都保存其来源和最相近的标准因子，供后续核对。"""
    cursor.execute(
        """INSERT INTO factor_discovery_history
           (code, name, category, factor_type, description, source_news_id, extracted_text,
            created_by_model, max_similarity_score, most_similar_factor_code)
           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
        (
            factor["code"],
            factor["name"],
            factor.get("category"),
            factor.get("type"),
            factor.get("logic_impact", ""),
            news_id,
            f"{factor['name']} {factor['code']}",
            model,
            score,
            match,
        ),
    )


def save_news_factor_relation(cursor, news_id: int, factor_id: int, factor: dict, model: str):
    """在写入关联时带出新闻发布时间，避免先为每个因子单独查询一次时间。"""
    cursor.execute(
        """INSERT INTO news_factor
           (news_id, factor_id, direction, driver, model, created_at, pub_time)
           VALUES (%s, %s, %s, %s, %s, %s, (SELECT pub_time FROM news WHERE id=%s))
           ON DUPLICATE KEY UPDATE
               direction=VALUES(direction), driver=VALUES(driver),
               created_at=VALUES(created_at), pub_time=VALUES(pub_time)""",
        (
            news_id,
            factor_id,
            factor.get("direction", "neutral"),
            factor.get("logic_impact", ""),
            model,
            datetime.now(),
            news_id,
        ),
    )
