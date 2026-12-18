"""只读核查隔离测试库的结构、任务状态和阶段数据量。"""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path

import pymysql
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env", override=True)


def _database_name() -> str:
    name = os.getenv("MYSQL_TEST_DATABASE", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_]+_test", name):
        raise SystemExit(f"[拒绝] 只允许核查 *_test，当前为 {name!r}")
    return name


def _config(database: str) -> dict:
    return {
        "host": os.getenv("MYSQL_HOST", "127.0.0.1"),
        "port": int(os.getenv("MYSQL_PORT", "3306")),
        "user": os.getenv("MYSQL_USER", "root"),
        "password": os.getenv("MYSQL_PASSWORD", ""),
        "database": database,
        "charset": "utf8mb4",
        "cursorclass": pymysql.cursors.DictCursor,
        "connect_timeout": 5,
        "read_timeout": 15,
    }


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--include-p2-details", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = _arguments()
    database = _database_name()
    result: dict[str, object] = {"database": database}
    with pymysql.connect(**_config(database)) as connection, connection.cursor() as cursor:
        cursor.execute("START TRANSACTION READ ONLY")
        cursor.execute("SELECT DATABASE() AS name")
        actual = str(cursor.fetchone()["name"])
        if actual != database:
            raise SystemExit(f"[拒绝] 实际连接库不一致: {actual!r}")

        cursor.execute(
            "SELECT COUNT(*) AS count FROM information_schema.tables WHERE table_schema=%s",
            (database,),
        )
        result["table_count"] = int(cursor.fetchone()["count"])
        cursor.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema=%s ORDER BY table_name",
            (database,),
        )
        actual_tables = {str(next(iter(row.values()))) for row in cursor.fetchall()}
        schema_text = (ROOT / "sql" / "schema_full.sql").read_text(encoding="utf-8")
        expected_tables = set(re.findall(r"^CREATE TABLE `([^`]+)`", schema_text, re.MULTILINE))
        result["missing_schema_tables"] = sorted(expected_tables - actual_tables)
        result["extra_schema_tables"] = sorted(actual_tables - expected_tables)

        phase_tables = {
            "p0_p1": ["news", "yield_data", "treasury_yield", "credit_curve", "futures_position"],
            "p2": ["research_public_event", "research_evidence_item", "research_event_impact", "research_event_analysis_task"],
            "p3": ["research_factor_definition", "research_factor_event", "research_factor_review_run", "research_factor_application"],
            "p4": ["factor_event_study", "research_signal_evaluation"],
            "p5": ["research_forecast_dataset", "research_forecast_model", "research_forecast_run", "research_forecast_evaluation"],
            "p6": ["research_portfolios", "research_positions", "research_risk_runs", "research_scenario_runs"],
            "p7": ["research_strategy_versions", "research_strategy_execution_attempts", "research_formal_backtest_results"],
            "p8": ["task_runs", "task_events", "llm_usage_log"],
        }
        counts: dict[str, dict[str, int | None]] = {}
        for phase, tables in phase_tables.items():
            counts[phase] = {}
            for table in tables:
                cursor.execute(
                    "SELECT COUNT(*) AS count FROM information_schema.tables WHERE table_schema=%s AND table_name=%s",
                    (database, table),
                )
                if int(cursor.fetchone()["count"]) != 1:
                    counts[phase][table] = None
                    continue
                cursor.execute(f"SELECT COUNT(*) AS count FROM `{table}`")
                counts[phase][table] = int(cursor.fetchone()["count"])
        result["phase_table_rows"] = counts

        queue_tables = {
            "research_event_analysis_task": "status",
            "research_report": "status",
            "policy_document": "status",
            "report_generation_tasks": "status",
            "daily_news_summary_tasks": "status",
            "task_runs": "status",
        }
        queues: dict[str, dict[str, int]] = {}
        active_states = {"queued", "pending", "running", "processing", "analyzing"}
        for table, column in queue_tables.items():
            cursor.execute(
                "SELECT COUNT(*) AS count FROM information_schema.columns WHERE table_schema=%s AND table_name=%s AND column_name=%s",
                (database, table, column),
            )
            if int(cursor.fetchone()["count"]) != 1:
                continue
            cursor.execute(f"SELECT `{column}` AS state, COUNT(*) AS count FROM `{table}` GROUP BY `{column}`")
            queues[table] = {
                str(row["state"]): int(row["count"])
                for row in cursor.fetchall()
                if str(row["state"]) in active_states
            }
        result["active_queues"] = queues
        result["has_active_ai_tasks"] = any(any(values.values()) for values in queues.values())

        cursor.execute(
            """SELECT model_name, provider_model, call_source,
                      COUNT(*) AS calls,
                      SUM(success) AS successes,
                      SUM(prompt_tokens) AS prompt_tokens,
                      SUM(completion_tokens) AS completion_tokens,
                      ROUND(AVG(latency_ms)) AS avg_latency_ms,
                      MIN(created_at) AS first_at,
                      MAX(created_at) AS last_at
                 FROM llm_usage_log
                GROUP BY model_name, provider_model, call_source
                ORDER BY first_at, model_name, call_source"""
        )
        result["llm_usage_summary"] = [
            {
                key: (value.isoformat(sep=" ") if hasattr(value, "isoformat") else value)
                for key, value in row.items()
            }
            for row in cursor.fetchall()
        ]
        if args.include_p2_details:
            cursor.execute(
                """SELECT n.source_news_id, e.canonical_title, e.fact_state,
                          i.asset_scope, i.instrument_id, i.target_metric,
                          i.target_direction, i.market_effect, i.analysis_state,
                          i.strength, i.confidence, i.reason,
                          i.transmission_path_json, i.invalidations_json,
                          i.evidence_ids_json, i.provider_model, i.prompt_version
                     FROM research_event_analysis_task t
                     JOIN news n ON n.id=t.news_id
                     JOIN research_public_event e ON e.id=t.event_id
                     JOIN research_event_impact i ON i.event_id=e.id AND i.is_current=1
                    ORDER BY n.id, i.asset_scope, i.instrument_id"""
            )
            result["p2_details"] = cursor.fetchall()
        connection.rollback()

    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, default=str))


if __name__ == "__main__":
    main()
