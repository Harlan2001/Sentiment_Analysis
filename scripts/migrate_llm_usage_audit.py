"""Explicit test-only, idempotent migration; never run ALTER as a logging side effect."""

from __future__ import annotations

import os
import re
from pathlib import Path


def migrate(connection) -> bool:
    with connection.cursor() as cursor:
        cursor.execute("SELECT DATABASE()")
        row = cursor.fetchone()
        database = next(iter(row.values())) if isinstance(row, dict) else row[0]
        if not database or not str(database).endswith("_test"):
            raise RuntimeError("Refused non-test session before migration")
        cursor.execute(
            "SELECT COUNT(*) FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='llm_usage_log' AND COLUMN_NAME='audit_json'"
        )
        row = cursor.fetchone()
        present = next(iter(row.values())) if isinstance(row, dict) else row[0]
        if present:
            return False
        sql = (Path(__file__).resolve().parents[1] / "sql/042_llm_usage_audit.sql").read_text(
            encoding="utf8"
        )
        cursor.execute(sql)
    connection.commit()
    return True


if __name__ == "__main__":
    import pymysql
    from dotenv import dotenv_values

    name = os.environ.get("MYSQL_TEST_DATABASE", "")
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", name):
        raise SystemExit("Explicit MYSQL_TEST_DATABASE ending _test required")
    env = {**dotenv_values(Path(__file__).resolve().parents[1] / ".env"), **os.environ}
    with pymysql.connect(
        host=env["MYSQL_HOST"],
        port=int(env.get("MYSQL_PORT", 3306)),
        user=env["MYSQL_USER"],
        password=env["MYSQL_PASSWORD"],
        database=name,
        charset="utf8mb4",
    ) as connection:
        print("audit_json added" if migrate(connection) else "audit_json already present")
