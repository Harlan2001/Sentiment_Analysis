from __future__ import annotations

from scripts.migrate_test_db import DATABASE_COLLATION, _normalize_schema


def test_normalizes_old_snapshot_to_production_collation():
    sql = ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;"

    assert DATABASE_COLLATION == "utf8mb4_unicode_ci"
    normalized = _normalize_schema(sql)
    assert "utf8mb4_0900_ai_ci" not in normalized
    assert "COLLATE=utf8mb4_unicode_ci" in normalized
