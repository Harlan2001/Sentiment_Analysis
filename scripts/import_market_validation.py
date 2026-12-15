"""One-shot immutable snapshot import. Preview by default; explicit verified *_test only."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.market_data.contracts import ValidationSnapshot, coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--expected-host")
    parser.add_argument("--expected-port", type=int)
    parser.add_argument("--expected-database")
    parser.add_argument("--expected-server-uuid")
    args = parser.parse_args()
    if args.file.stat().st_size > 1000000:
        raise ValueError("验收快照超出大小上限")
    raw = args.file.read_bytes()
    try:
        snapshot = ValidationSnapshot.model_validate_json(raw)
    except ValidationError:
        raise ValueError("快照字段或质量校验失败；为保护原始数据，不输出字段值") from None
    result = {"dry_run": not args.execute, "snapshot_key": snapshot.snapshot_key,
              "validation_cutoff_at": snapshot.validation_cutoff_at.isoformat(),
              "record_count": len(snapshot.records), "sha256": hashlib.sha256(raw).hexdigest(),
              "covered_instruments": sum(r["state"] == "available" for r in coverage(snapshot))}
    if args.execute:
        from backend.common.database import DatabaseConfig, init_database
        from backend.config.config import MYSQL_CONFIG
        from backend.repositories.market_snapshot_repository import MarketSnapshotRepository

        actual = (MYSQL_CONFIG["host"], MYSQL_CONFIG["port"], MYSQL_CONFIG["database"])
        expected = (args.expected_host, args.expected_port, args.expected_database)
        if (actual != expected or not args.expected_server_uuid or not actual[2].endswith("_test")
                or os.getenv("MYSQL_TEST_DATABASE") != actual[2]):
            raise ValueError("须显式核验主机、端口、*_test 名称、服务器 UUID 及测试库环境变量")
        init_database(DatabaseConfig(**MYSQL_CONFIG), max_connections=3)
        repository = MarketSnapshotRepository()
        with repository._connection() as conn, conn.cursor() as cur:
            cur.execute("SELECT DATABASE() AS db,@@server_uuid AS uuid")
            row = cur.fetchone()
            if (row["db"], row["uuid"]) != (expected[2], args.expected_server_uuid):
                raise ValueError("数据库或服务器身份不符")
        result["task_run_id"] = repository.save_test_snapshot(snapshot)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
