"""在隔离测试库小批验证旧新闻分析、P5报告和P6组合解释。"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from datetime import date
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

EXPECTED_SHORT_MODEL = "deepseek"
EXPECTED_PROVIDER_MODEL = "deepseek-v4.1-flash-1017"
SOURCE_IDS = ("pboc-rrr-cut-2024-09-27", "us-cpi-2024-01-hot")
REPORT_DATE = "2024-09-27"
MAX_CALLS = 8
MAX_ESTIMATED_COST_CNY = 2.00


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--confirm-paid-call", action="store_true")
    return parser.parse_args()


def _database() -> str:
    database = os.getenv("MYSQL_TEST_DATABASE", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", database):
        raise SystemExit(f"[拒绝] 写入目标必须是 *_test，当前为 {database!r}")
    return database


def _config(database: str) -> dict:
    return {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": database,
        "charset": "utf8mb4",
        "cursorclass": pymysql.cursors.DictCursor,
    }


def _approved() -> bool:
    return os.getenv("P8_EXTERNAL_LLM_APPROVED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


async def _run() -> None:
    args = _arguments()
    if not args.confirm_paid_call or not _approved():
        raise SystemExit(
            "[拒绝] 真实调用需要 P8_EXTERNAL_LLM_APPROVED=true "
            "且显式传入 --confirm-paid-call"
        )
    if os.getenv("ANALYSIS_MODEL_NAME", "") != EXPECTED_SHORT_MODEL:
        raise SystemExit("[拒绝] ANALYSIS_MODEL_NAME 必须为公司配置的 deepseek")

    database = _database()
    config = _config(database)
    with pymysql.connect(**config) as connection, connection.cursor() as cursor:
        cursor.execute("SELECT COALESCE(MAX(id),0) AS id FROM llm_usage_log")
        before_usage_id = int(cursor.fetchone()["id"])
        placeholders = ",".join(["%s"] * len(SOURCE_IDS))
        cursor.execute(
            f"SELECT id,source_news_id FROM news WHERE source_news_id IN ({placeholders})",
            SOURCE_IDS,
        )
        rows = cursor.fetchall()
    news_ids = {str(row["source_news_id"]): int(row["id"]) for row in rows}
    missing = [source_id for source_id in SOURCE_IDS if source_id not in news_ids]
    if missing:
        raise SystemExit(f"[阻断] 缺少公开测试新闻: {missing}")

    from backend.analysis.analyzer import process_single_news_analysis
    from backend.analysis.generate_report import generate_for_news_date
    from backend.common.database import DatabaseConfig, init_database
    from backend.strategy.portfolio_analysis import analyze_portfolio_strategy

    pool_config = dict(config)
    pool_config.pop("cursorclass")
    init_database(DatabaseConfig(**pool_config), max_connections=3)

    analyses = []
    for source_id in SOURCE_IDS:
        result = await process_single_news_analysis(
            news_ids[source_id], model_name=EXPECTED_SHORT_MODEL, force_restart=True
        )
        if not result.get("success"):
            raise SystemExit(f"[阻断] 旧新闻分析失败: {source_id}: {result.get('message')}")
        analyses.append(
            {
                "source_news_id": source_id,
                "direction": result["analysis"].get("direction"),
                "horizon": result["analysis"].get("horizon"),
                "factor_count": len(result["analysis"].get("factors") or []),
                "reason": str(result["analysis"].get("reason") or "")[:300],
            }
        )

    if not generate_for_news_date(REPORT_DATE, test_only=True):
        raise SystemExit("[阻断] 旧 P5 测试报告生成失败")
    portfolio = await analyze_portfolio_strategy(
        target_news_date=date.fromisoformat(REPORT_DATE),
        model_name=EXPECTED_SHORT_MODEL,
        force_refresh=True,
    )

    with pymysql.connect(**config) as connection, connection.cursor() as cursor:
        cursor.execute(
            """SELECT provider_model,prompt_tokens,completion_tokens,total_tokens,
                      success,latency_ms,call_source
                 FROM llm_usage_log WHERE id>%s ORDER BY id""",
            (before_usage_id,),
        )
        usage = cursor.fetchall()
        cursor.execute(
            """SELECT forecast_type,prediction,model_name,prompt_version
                 FROM forecast_report
                WHERE trade_date=%s AND forecast_type='full_report_test'""",
            (REPORT_DATE,),
        )
        forecast_row = cursor.fetchone()
        cursor.execute(
            """SELECT COUNT(*) AS count FROM forecast_report
                WHERE trade_date=%s AND forecast_type='full_report'""",
            (REPORT_DATE,),
        )
        formal_report_count = int(cursor.fetchone()["count"])

    if len(usage) > MAX_CALLS:
        raise SystemExit(f"[阻断] 实际调用 {len(usage)} 次，超过 {MAX_CALLS} 次上限")
    if any(not row["success"] for row in usage):
        raise SystemExit("[阻断] 旧链路存在失败调用")
    if any(str(row["provider_model"]) != EXPECTED_PROVIDER_MODEL for row in usage):
        raise SystemExit("[阻断] 旧链路实际模型不是公司 deepseek-v4.1-flash-1017")
    prompt_tokens = sum(int(row["prompt_tokens"] or 0) for row in usage)
    completion_tokens = sum(int(row["completion_tokens"] or 0) for row in usage)
    estimated_cost = prompt_tokens * 12 / 1_000_000 + completion_tokens * 24 / 1_000_000
    if estimated_cost > MAX_ESTIMATED_COST_CNY:
        raise SystemExit(f"[阻断] 旧链路费用超过上限: {estimated_cost:.6f}元")
    if not forecast_row or formal_report_count:
        raise SystemExit("[阻断] P5 测试报告未隔离或覆盖了正式报告")
    forecast = json.loads(forecast_row["prediction"])
    if forecast.get("test_only") is not True:
        raise SystemExit("[阻断] P5 测试报告缺少 test_only 标记")

    print(
        json.dumps(
            {
                "status": "ok",
                "analyses": analyses,
                "forecast": {
                    "trade_date": REPORT_DATE,
                    "forecast_type": forecast_row["forecast_type"],
                    "model_name": forecast_row["model_name"],
                    "prompt_version": forecast_row["prompt_version"],
                    "top_level_keys": sorted(forecast),
                },
                "portfolio": {
                    "model_name": portfolio["meta"]["model_name"],
                    "news_count": portfolio["meta"]["news_count"],
                    "cache_hit": portfolio["meta"]["cache_hit"],
                    "general": portfolio["analysis"]["general"],
                },
                "usage": {
                    "calls": len(usage),
                    "by_source": {
                        source: sum(1 for row in usage if row["call_source"] == source)
                        for source in sorted({str(row["call_source"]) for row in usage})
                    },
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": sum(int(row["total_tokens"] or 0) for row in usage),
                    "avg_latency_ms": round(
                        sum(int(row["latency_ms"] or 0) for row in usage) / len(usage)
                    ),
                    "estimated_cost_cny": round(estimated_cost, 6),
                    "max_cost_cny": MAX_ESTIMATED_COST_CNY,
                },
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    asyncio.run(_run())
