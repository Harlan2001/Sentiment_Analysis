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
        if not terms:
            return {}
        placeholders = ",".join(["%s"] * len(terms))
        with self._connection() as conn:
            with conn.cursor() as cursor:
                cursor.execute(
                    f"""SELECT period, date, value FROM (
                            SELECT period, date, value,
                                   ROW_NUMBER() OVER (PARTITION BY period ORDER BY date DESC) AS rn
                              FROM yield_data
                             WHERE period IN ({placeholders})
                        ) ranked
                        WHERE rn <= %s
                        ORDER BY period, date""",
                    (*terms, limit),
                )
                rows = cursor.fetchall()
        result = {term: [] for term in terms}
        for row in rows:
            result.setdefault(row["period"], []).append({"date": str(row["date"]), "value": float(row["value"])})
        return result
