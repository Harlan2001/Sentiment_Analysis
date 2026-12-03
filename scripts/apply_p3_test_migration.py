"""安全地把 P2/P3 增量结构应用到显式的 ``*_test`` 数据库。

只用于开发/测试库；不会操作生产库，也不会写入任何因子结论或调用模型。
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
P2_SCRIPT = ROOT / "scripts" / "apply_p2_test_migration.py"
MIGRATION = ROOT / "sql" / "035_research_factors.sql"
TEST_DATABASE = os.getenv("MYSQL_TEST_DATABASE", "Sentiment_analysis_test").strip()


def main() -> None:
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", TEST_DATABASE):
        raise SystemExit(f"[拒绝] 只允许 *_test 测试库，当前为 {TEST_DATABASE!r}")

    # P3 外键依赖 P2 公共事件与影响表，先复用已有的安全增量脚本。
    import subprocess
    import sys

    subprocess.run([sys.executable, str(P2_SCRIPT)], check=True)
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
