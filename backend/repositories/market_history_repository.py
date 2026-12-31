"""B03 独立有界只读区间查询；不改变旧市场仓储行为。"""

from __future__ import annotations

from datetime import date

from backend.repositories.base import BaseRepository
from backend.research.instrument_catalog import ResolvedInstrument


class MarketHistoryRepository(BaseRepository):
    def read_window(self, context: ResolvedInstrument, start: date, end: date) -> list[dict]:
        """限制旧行情表的查询跨度，按资产选择数据表及对应的原始指标。"""
        if start > end or (end - start).days > 365 or context.source_mode != "legacy":
            raise ValueError("无效的旧行情历史区间")
        # 201为截断探测哨兵；所有用户参数均绑定。
        queries = {
            "cn_gov_bond": """SELECT date AS day, value FROM yield_data
                WHERE period=%s AND date BETWEEN %s AND %s ORDER BY date ASC LIMIT 201""",
            "credit_bond": """SELECT c.trade_date AS day,
                (c.value-y.value)*100 AS value FROM credit_curve c
                LEFT JOIN yield_data y ON y.date=c.trade_date AND y.period=c.term
                WHERE c.term=%s AND c.trade_date BETWEEN %s AND %s
                ORDER BY c.trade_date ASC LIMIT 201""",
            "us_treasury": """SELECT trade_date AS day, value FROM treasury_yield
                WHERE term=%s AND trade_date BETWEEN %s AND %s
                ORDER BY trade_date ASC LIMIT 201""",
            "cn_treasury_futures": """SELECT trade_date AS day, contract,
                SUM(long_position) AS long_total, SUM(short_position) AS short_total
                FROM futures_position WHERE variety=%s AND trade_date BETWEEN %s AND %s
                GROUP BY trade_date, contract ORDER BY trade_date ASC, contract ASC LIMIT 201""",
        }
        query = queries[context.asset_scope].replace(
            "SELECT ", "SELECT /*+ MAX_EXECUTION_TIME(10000) */ ", 1
        )
        with self._connection() as conn, conn.cursor() as cursor:
            cursor.execute(query, (context.selector, start, end))
            return list(cursor.fetchall())
