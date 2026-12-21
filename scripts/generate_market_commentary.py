"""One explicit paid request at most; test-only and idempotent by immutable input."""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def approved_price(provider, endpoint):
    from backend.common.usage_audit import build_audit

    quote = build_audit(provider_model=provider, tokens=(1, 1), known=True, endpoint=endpoint)
    if quote["estimate_status"] != "estimated_not_billed":
        raise ValueError("真实调用前必须配置匹配模型和端点的有效价格版本")
    return quote["price_snapshot"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--snapshot-key", required=True)
    parser.add_argument("--expected-server-uuid", required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--max-cost-cny", default="0.20")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    from backend.common.database import DatabaseConfig, get_repo_connection, init_database
    from backend.common.llm_budget import RequestBudget, request_budget
    from backend.common.llm_call import llm_chat
    from backend.config.config import MYSQL_CONFIG, get_analysis_model_info, get_llm_base_url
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
    limit = Decimal(args.max_cost_cny)
    if not limit.is_finite() or not 0 < limit <= Decimal("2"):
        raise ValueError("费用上限必须在0到2元之间")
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
    records = []
    reserved = Decimal("0")

    def reserve(amount):
        nonlocal reserved
        if result["requests"] >= 1 or reserved + amount > limit:
            raise RuntimeError("请求数或费用上限触发停止")
        result["requests"] += 1
        reserved += amount

    if args.execute and existing is None:
        price = approved_price(provider, get_llm_base_url())
        guard = RequestBudget(provider, price["input_per_million"], price["output_per_million"],
                              reserve, records.append, strict_usage=True)
        started = time.monotonic()
        try:
            with request_budget(guard):
                raw = llm_chat(messages(snapshot), model="deepseek", provider_model=provider,
                               call_source="market_commentary", max_tokens=2000, temperature=0.1,
                               timeout=90, response_format={"type": "json_object"},
                               extra_body={"enable_thinking": False})
            usage = {"requests": result["requests"], "records": records,
                     "latency_ms": round((time.monotonic() - started) * 1000),
                     "price_snapshot": price, "cost_basis": "版本化价格估算，非账单",
                     "billed_amount": None}
            prepared = package(snapshot, raw, model=provider, usage=usage)
            result["task_run_id"] = repository.save_test(snapshot, prepared)
            result["state"] = "completed"
        except Exception as error:
            result.update(state="failed", error_type=type(error).__name__)
            raise
        finally:
            result.update(usage=records, reserved_cost_cny=str(reserved),
                          latency_ms=round((time.monotonic() - started) * 1000), billed_amount=None)
            Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf8")
    else:
        result["state"] = "reused" if existing else "dry_run"
        Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf8")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
