"""Explicit manifest only; defaults to a write-free, model-free P2 preview."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def parser():
    result = argparse.ArgumentParser(description="P2 代表性样本验证（仅 *_test；默认 dry-run）")
    result.add_argument("--manifest", required=True, help="含 policy 对象的本地 JSON；不得包含凭据")
    action = result.add_mutually_exclusive_group()
    action.add_argument("--execute", action="store_true")
    action.add_argument("--dry-run", action="store_true")
    result.add_argument("--idempotency-key")
    result.add_argument("--resume", action="store_true")
    result.add_argument(
        "--retry-failed", action="store_true", help="显式重试已知响应失败阶段；不重发计费未知请求"
    )
    result.add_argument("--stop-file")
    result.add_argument("--stop-key")
    result.add_argument("--recover-run-id", type=int)
    return result


def main():
    args = parser().parse_args()
    from backend.common.database import DatabaseConfig, init_database
    from backend.config.config import MYSQL_CONFIG
    from backend.event_analysis.batch_policy import EventBatchPolicy
    from backend.event_analysis.batch_runner import EventBatchRunner

    manifest = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    values = manifest["policy"]
    values["news_ids"] = tuple(values["news_ids"])
    values["news_hashes"] = tuple(tuple(pair) for pair in values["news_hashes"])
    values["review_decisions"] = tuple(tuple(pair) for pair in values.get("review_decisions", []))
    policy = EventBatchPolicy(**values)
    # Explicit process env wins over .env in config; never silently redirect a production target.
    if not MYSQL_CONFIG["database"].endswith("_test"):
        raise SystemExit("拒绝：MYSQL_DATABASE 必须显式指向 *_test")
    init_database(DatabaseConfig(**MYSQL_CONFIG))
    runner = EventBatchRunner()
    runner.repository.verify_target(policy.expected_server_uuid)
    if args.stop_key:
        if not args.execute:
            raise SystemExit("写入停止标记需要 --execute")
        result = {"stop_requested": runner.repository.request_stop(args.stop_key)}
    elif args.recover_run_id:
        result = runner.repository.recover(args.recover_run_id, dry_run=not args.execute)
    else:
        result = runner.run(
            policy,
            dry_run=not args.execute,
            idempotency_key=args.idempotency_key,
            resume=args.resume,
            retry_failed=args.retry_failed,
            stop_file=args.stop_file,
        )
    # Checkpoints contain model responses; console output is deliberately aggregate-only.
    print(
        json.dumps(
            {key: value for key, value in result.items() if key not in {"items", "usage"}},
            ensure_ascii=False,
            default=str,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
