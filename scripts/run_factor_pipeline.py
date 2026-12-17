"""P3 representative batches. Explicit content-bound manifest; default dry-run."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def parser():
    p = argparse.ArgumentParser(description="P3 真因子流水线；默认 dry-run，仅 *_test")
    p.add_argument("--manifest", required=True)
    action = p.add_mutually_exclusive_group()
    action.add_argument("--execute", action="store_true")
    action.add_argument("--dry-run", action="store_true")
    p.add_argument("--idempotency-key")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--stop-file")
    p.add_argument("--stop-key")
    return p


def main():
    args = parser().parse_args()
    from backend.common.database import DatabaseConfig, init_database
    from backend.config.config import MYSQL_CONFIG
    from backend.factor.pipeline import FactorPipelinePolicy, FactorPipelineRunner

    if not MYSQL_CONFIG["database"].endswith("_test"):
        raise SystemExit("拒绝：P3 本轮仅允许 *_test")
    values = json.loads(Path(args.manifest).read_text(encoding="utf-8"))["policy"]
    values["news_ids"] = tuple(values["news_ids"])
    values["context_hashes"] = tuple(tuple(pair) for pair in values["context_hashes"])
    policy = FactorPipelinePolicy(**values)
    init_database(DatabaseConfig(**MYSQL_CONFIG), max_connections=6)
    runner = FactorPipelineRunner()
    runner.repository.verify_target(policy.expected_server_uuid)
    if args.stop_key:
        if not args.execute:
            raise SystemExit("停止标志写入需要 --execute")
        result = {"stop_requested": runner.repository.request_stop(args.stop_key)}
    else:
        result = runner.run(
            policy,
            dry_run=not args.execute,
            idempotency_key=args.idempotency_key,
            resume=args.resume,
            stop_file=args.stop_file,
        )
    print(
        json.dumps(
            {k: v for k, v in result.items() if k not in {"items", "usage"}},
            ensure_ascii=False,
            default=str,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
