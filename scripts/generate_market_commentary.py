"""One explicit paid request at most; test-only and idempotent by immutable input."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot-key", required=True)
    parser.add_argument("--expected-server-uuid", required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    from backend.common.database import DatabaseConfig, get_repo_connection, init_database
    from backend.common.llm_call import llm_chat
    from backend.config.config import MYSQL_CONFIG, get_analysis_model_info
    from backend.market_data.commentary import (
        MarketCommentaryRepository,
        facts,
        messages,
        package,
    )
    from backend.repositories.market_snapshot_repository import MarketSnapshotRepository

    database = MYSQL_CONFIG["database"]
    if not database.endswith("_test") or database != os.getenv("MYSQL_TEST_DATABASE"):
        raise RuntimeError("必须显式指定一致的MYSQL_DATABASE/MYSQL_TEST_DATABASE且以_test结尾")
    init_database(DatabaseConfig(**MYSQL_CONFIG), max_connections=3)
    with get_repo_connection() as conn, conn.cursor() as cursor:
        cursor.execute("SELECT DATABASE() AS db,@@server_uuid AS uuid")
        if cursor.fetchone() != {"db": database, "uuid": args.expected_server_uuid}:
            raise RuntimeError("实际测试库身份不符")
    snapshot = MarketSnapshotRepository().get(args.snapshot_key)
    if snapshot is None:
        raise ValueError("行情快照不存在")
    evidence = facts(snapshot)
    repository = MarketCommentaryRepository()
    existing = repository.get(snapshot)
    provider = get_analysis_model_info("deepseek")["provider_model"]
    result = {"database": database, "snapshot_key": snapshot.snapshot_key, "facts": len(evidence),
              "model": provider, "requests": 0, "idempotent_reuse": existing is not None,
              "production_writes": 0, "formal_qualification_changed": False}
    if args.execute and existing is None:
        started = time.monotonic()
        try:
            prompt = messages(snapshot)
            result["requests"] = 1
            raw = llm_chat(
                prompt, model="deepseek", provider_model=provider,
                call_source="market_commentary", max_tokens=2000, temperature=0.1,
                timeout=90, response_format={"type": "json_object"},
                extra_body={"enable_thinking": False},
            )
            # llm_chat records actual token usage in the shared usage log.
            usage = {"requests": 1, "latency_ms": round((time.monotonic() - started) * 1000),
                     "billed_amount": None}
            prepared = package(snapshot, raw, model=provider, usage=usage)
            result["task_run_id"] = repository.save_test(snapshot, prepared)
            result["state"] = "completed"
        except Exception as error:
            result.update(state="failed", error_type=type(error).__name__)
            raise
        finally:
            result.update(latency_ms=round((time.monotonic() - started) * 1000), billed_amount=None)
            Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf8")
    else:
        result["state"] = "reused" if existing is not None else "dry_run"
        Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
