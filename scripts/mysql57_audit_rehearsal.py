"""Test-only MySQL 5.7 single-column migration; never accepts production schema names."""

import os
import re

PRODUCTION_UUIDS = {
    "ea3504ee-fb2d-11f0-8932-fa163e50f24d",
    "4abed3df-f2f8-11f1-89e6-fa163eda580b",
    "7f678dcf-c5dd-11ec-9b10-0242ac110002",
}


def migrate(connection, database: str, expected_uuid: str) -> bool:
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", database):
        raise ValueError("Only explicit *_test schemas are accepted")
    if os.environ.get("MYSQL_TEST_DATABASE") != database:
        raise ValueError("Explicit test environment mismatch")
    if not expected_uuid or expected_uuid in PRODUCTION_UUIDS:
        raise ValueError("An isolated test server UUID is required")
    with connection.cursor() as cursor:
        cursor.execute("SELECT DATABASE(),@@server_uuid,@@version")
        actual = cursor.fetchone()
        if actual[:2] != (database, expected_uuid) or actual[2] not in {"5.7.44", "5.7.44-log"}:
            raise ValueError("Isolated MySQL 5.7.44 identity mismatch")
        cursor.execute(
            "SELECT DATA_TYPE,IS_NULLABLE,COLUMN_DEFAULT FROM information_schema.columns "
            "WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='llm_usage_log' "
            "AND COLUMN_NAME='audit_json'"
        )
        column = cursor.fetchone()
        if column is not None:
            if column != ("json", "YES", None):
                raise ValueError("Existing audit column definition mismatch")
            return False
        cursor.execute("SET SESSION lock_wait_timeout=5")
        cursor.execute(
            f"ALTER TABLE `{database}`.`llm_usage_log` ADD COLUMN audit_json JSON DEFAULT NULL "
            "COMMENT '本地调用、供应商标识及版本化用量估算；非账单', "
            "ALGORITHM=INPLACE, LOCK=NONE"
        )
    connection.commit()
    if migrate(connection, database, expected_uuid):
        raise RuntimeError("Migration did not converge")
    return True
