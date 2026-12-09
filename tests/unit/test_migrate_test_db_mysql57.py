from __future__ import annotations

from scripts.migrate_test_db import _database_collation, _normalize_schema_for_server


def test_mysql57_uses_supported_collation_and_normalizes_schema():
    sql = (
        "CREATE TABLE `example` ("
        "`id` bigint NOT NULL"
        ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;"
    )

    assert _database_collation("5.7.44") == "utf8mb4_unicode_ci"
    normalized = _normalize_schema_for_server(sql, "5.7.44")
    assert "utf8mb4_0900_ai_ci" not in normalized
    assert "COLLATE=utf8mb4_unicode_ci" in normalized


def test_mysql8_uses_same_compatible_collation_and_normalizes_old_snapshot():
    sql = ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;"

    assert _database_collation("8.0.40") == "utf8mb4_unicode_ci"
    normalized = _normalize_schema_for_server(sql, "8.0.40")
    assert "utf8mb4_0900_ai_ci" not in normalized
    assert "COLLATE=utf8mb4_unicode_ci" in normalized
