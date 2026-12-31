"""中国国债旧 `yield_data` 的 P1 只读适配仓储。"""

from __future__ import annotations

from typing import Any

from backend.repositories.base import BaseRepository


class MarketObservationRepository(BaseRepository):
    def latest_date(self) -> Any:
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT MAX(date) AS latest FROM yield_data")
                row = cursor.fetchone()
        return row["latest"] if row else None

    def get_cn_yield_series(self, terms: list[str], limit: int = 60) -> dict[str, list[dict[str, Any]]]:
        """按期限分别读取最近若干条国债收益率，再按日期升序返回各条曲线。"""
        if not terms:
            return {}
        result: dict[str, list[dict[str, Any]]] = {term: [] for term in terms}
        with self._connection() as conn:
            with conn.cursor() as cursor:
                # 按期限分别取最近 N 条。
                for term in terms:
                    cursor.execute(
                        """SELECT date, value
                             FROM yield_data
                            WHERE period = %s
                            ORDER BY date DESC
                            LIMIT %s""",
                        (term, limit),
                    )
                    rows = cursor.fetchall()
                    result[term] = [
                        {"date": str(row["date"]), "value": float(row["value"])}
                        for row in reversed(rows)
                    ]
        return result
