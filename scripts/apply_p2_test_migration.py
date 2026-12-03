"""安全地把 P2 增量结构应用到显式的 ``*_test`` 数据库。

本脚本绝不接受非测试库；生产部署仍需按 sql/README.md 人工审核执行。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
MIGRATION = ROOT / "sql" / "033_research_event_analysis.sql"
VERSION_MIGRATION = ROOT / "sql" / "034_research_event_impact_versioning.sql"
TEST_DATABASE = os.getenv("MYSQL_TEST_DATABASE", "Sentiment_analysis_test").strip()


def main() -> None:
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", TEST_DATABASE):
        raise SystemExit(f"[拒绝] 只允许 *_test 测试库，当前为 {TEST_DATABASE!r}")
    conn = pymysql.connect(
        host=os.getenv("MYSQL_HOST", "127.0.0.1"),
        port=int(os.getenv("MYSQL_PORT", "3306")),
        user=os.getenv("MYSQL_USER", "root"),
        password=os.getenv("MYSQL_PASSWORD", ""),
        database=TEST_DATABASE,
        charset="utf8mb4",
        client_flag=pymysql.constants.CLIENT.MULTI_STATEMENTS,
    )
    try:
        with conn.cursor() as cursor:
            cursor.execute("SHOW TABLES LIKE 'research_event_analysis_task'")
            marker_exists = cursor.fetchone() is not None
            statements = [part.strip() for part in MIGRATION.read_text(encoding="utf-8").split(";") if "CREATE TABLE" in part]
            for statement in statements:
                match = re.search(r"CREATE TABLE `([^`]+)`", statement)
                if not match:
                    continue
                table = match.group(1)
                cursor.execute("SHOW TABLES LIKE %s", (table,))
                if cursor.fetchone():
                    print(f"[keep] {table} 已存在")
                    continue
                cursor.execute(statement)
                print(f"[create] {table}")
            cursor.execute(
                """SELECT 1 FROM information_schema.COLUMNS
                    WHERE TABLE_SCHEMA=%s AND TABLE_NAME='research_event_impact'
                      AND COLUMN_NAME='is_current'""",
                (TEST_DATABASE,),
            )
            if not cursor.fetchone():
                cursor.execute(VERSION_MIGRATION.read_text(encoding="utf-8"))
                print("[alter] research_event_impact 已启用历史版本")
            elif marker_exists:
                print(f"[keep] {TEST_DATABASE} 已包含完整 P2 结构")
            conn.commit()
        print(f"[ok] 已向 {TEST_DATABASE} 应用 {MIGRATION.name}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
