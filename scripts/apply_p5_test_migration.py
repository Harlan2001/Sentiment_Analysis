"""仅向显式 ``*_test`` 数据库应用P5预测结构；绝不接受生产库。"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
MIGRATION = ROOT / "sql" / "036_research_forecast.sql"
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
        statements = [
            part.strip()
            for part in MIGRATION.read_text(encoding="utf-8").split(";")
            if "CREATE TABLE" in part
        ]
        with conn.cursor() as cursor:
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
            conn.commit()
        print(f"[ok] 已向 {TEST_DATABASE} 应用 {MIGRATION.name}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
