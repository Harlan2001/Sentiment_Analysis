"""把隔离测试库中无有效租约的 AI 任务标记为失败，防止后续误执行。"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)


def main() -> None:
    database = os.getenv("MYSQL_TEST_DATABASE", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", database):
        raise SystemExit(f"[拒绝] 只允许处理 *_test，当前为 {database!r}")

    from backend.common.database import DatabaseConfig, init_database
    from backend.task_execution.queue import AITaskQueue

    init_database(
        DatabaseConfig(
            host=os.getenv("MYSQL_HOST", "127.0.0.1"),
            port=int(os.getenv("MYSQL_PORT", "3306")),
            user=os.getenv("MYSQL_USER", "root"),
            password=os.getenv("MYSQL_PASSWORD", ""),
            database=database,
            charset=os.getenv("MYSQL_CHARSET", "utf8mb4"),
        ),
        max_connections=2,
    )
    recovered = AITaskQueue.from_environment().recover_interrupted()
    print(f"[recover] database={database} recovered={recovered}")


if __name__ == "__main__":
    main()
