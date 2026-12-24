"""Single-column release migration rehearsal. This entry point accepts test databases only."""

from __future__ import annotations

import os
import re

EXPECTED_UUID = "7f678dcf-c5dd-11ec-9b10-0242ac110002"
DDL = (
    "ALTER TABLE llm_usage_log ADD COLUMN audit_json JSON DEFAULT NULL "
    "COMMENT '本地调用、供应商标识及版本化用量估算；非账单', ALGORITHM=INSTANT"
)


def migrate(connection, database: str, expected_uuid: str) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", database):
        raise ValueError("Explicit test database required")
    if os.environ.get("MYSQL_TEST_DATABASE") != database or not expected_uuid:
        raise ValueError("Explicit test environment and server UUID required")
    with connection.cursor() as cursor:
        cursor.execute("SELECT DATABASE(),@@server_uuid")
        if tuple(cursor.fetchone()) != (database, expected_uuid):
            raise ValueError("Session identity mismatch")
        cursor.execute(
            "SELECT DATA_TYPE,IS_NULLABLE,COLUMN_DEFAULT FROM information_schema.COLUMNS "
            "WHERE TABLE_SCHEMA=%s AND TABLE_NAME='llm_usage_log' AND COLUMN_NAME='audit_json'",
            (database,),
        )
        column = cursor.fetchone()
        if column:
            if tuple(column) != ("json", "YES", None):
                raise ValueError("Existing audit column has an incompatible definition")
            return False
        cursor.execute("SET SESSION lock_wait_timeout=5")
        cursor.execute(DDL)
    connection.commit()
    # Re-enter the same validation path, including the exact resulting type.
    if migrate(connection, database, expected_uuid):
        raise RuntimeError("Migration did not converge")
    return True
