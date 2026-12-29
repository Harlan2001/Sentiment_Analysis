"""按当前有效 P2/P3/综合结果重算七项静态重要性，不重跑模型。

默认仅预览，--execute 才写入原 news_importance_score 表：
    uv run python -m scripts.deploy.recompute_news_importance --all
    uv run python -m scripts.deploy.recompute_news_importance --all --execute
    uv run python -m scripts.deploy.recompute_news_importance --window 30 --dry-run

所有范围均从 2026-11-22 起，分批读完，不设处理总量上限。时间衰减留待读时计算。
"""

from __future__ import annotations

import argparse
import time

from dotenv import load_dotenv

load_dotenv()

from backend.common.database import DatabaseConfig, init_database  # noqa: E402
from backend.config.config import MULTI_ASSET_SCORE_VERSION, MYSQL_CONFIG  # noqa: E402
from backend.recommend.scoring import score_all  # noqa: E402


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="新闻重要性分回算")
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--all", action="store_true", help="回算2026-11-22起全部当前可评分新闻")
    scope.add_argument("--window", type=int, metavar="N", help="仅回算近 N 天新闻")
    parser.add_argument("--version", default=MULTI_ASSET_SCORE_VERSION, choices=[MULTI_ASSET_SCORE_VERSION])
    parser.add_argument("--batch-size", type=int, default=500, help="分批大小")
    parser.add_argument("--start-time", default="2026-11-22T00:00:00")
    parser.add_argument("--end-time")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--execute", action="store_true", help="执行评分写入；缺省只读预览")
    action.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    init_database(DatabaseConfig(**MYSQL_CONFIG))

    started = time.time()
    written = score_all(
        window_days=None if args.all else args.window,
        batch_size=args.batch_size,
        version=args.version,
        start_time=args.start_time, end_time=args.end_time, dry_run=not args.execute,
    )
    elapsed = time.time() - started
    scope = "全量" if args.all else f"近 {args.window} 天"
    print(f"[{scope}] {'执行' if args.execute else '只读预览'}: {written}, 耗时 {elapsed:.1f}s, version={args.version}")
    if written["failed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
