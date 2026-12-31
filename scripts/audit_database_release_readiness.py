"""Read-only release evidence; never migrates, repairs, or copies database contents."""

from __future__ import annotations

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pymysql
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_DATABASE = "Sentiment_analysis"


def validate_target(database: str, expected_uuid: str, production_readonly: bool) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_]+", database):
        raise ValueError("Invalid database identifier")
    if not database.endswith("_test") and not (
        production_readonly and database == PRODUCTION_DATABASE
    ):
        raise ValueError("Explicit *_test target or production read-only acknowledgement required")
    if not expected_uuid.strip():
        raise ValueError("Expected server UUID is required")


def normalized_type(value: str) -> str:
    return re.sub(r"\b(tinyint|smallint|mediumint|int|bigint)\(\d+\)", r"\1", value.lower())


def expected_schema(text: str) -> dict:
    """Compare column types/nullability and index names; not a full DDL equivalence proof."""
    result = {}
    for table, body in re.findall(
        r"CREATE TABLE `([^`]+)` \((.*?)\n\) ENGINE=", text, re.DOTALL
    ):
        columns = {}
        for line in body.splitlines():
            match = re.match(r"\s*`([^`]+)` (.*)", line)
            if not match:
                continue
            name, declaration = match.groups()
            column_type = re.split(
                r"\s+(?:NOT NULL|NULL|DEFAULT|COMMENT|COLLATE|CHARACTER SET|AUTO_INCREMENT)\b",
                declaration,
                maxsplit=1,
                flags=re.IGNORECASE,
            )[0].rstrip(",")
            columns[name] = {
                "type": normalized_type(column_type),
                "nullable": "NOT NULL" not in declaration,
            }
        indexes = set(re.findall(r"(?:UNIQUE KEY|KEY) `([^`]+)`", body))
        if "PRIMARY KEY" in body:
            indexes.add("PRIMARY")
        result[table] = {"columns": columns, "indexes": indexes}
    if not result:
        raise ValueError("Empty or unsupported schema snapshot")
    return result


def compare_schema(expected: dict, columns: list[dict], indexes: list[dict]) -> dict:
    actual = {}
    for row in columns:
        actual.setdefault(row["table_name"], {})[row["column_name"]] = {
            "type": normalized_type(row["column_type"]),
            "nullable": row["is_nullable"] == "YES",
        }
    actual_indexes: dict[str, set] = {}
    for row in indexes:
        actual_indexes.setdefault(row["table_name"], set()).add(row["index_name"])
    missing_columns, extra_columns, changed_columns, missing_indexes = [], [], [], []
    for table in sorted(set(expected) & set(actual)):
        wanted, found = expected[table]["columns"], actual[table]
        missing_columns.extend(f"{table}.{column}" for column in sorted(wanted.keys() - found.keys()))
        extra_columns.extend(f"{table}.{column}" for column in sorted(found.keys() - wanted.keys()))
        for column in sorted(wanted.keys() & found.keys()):
            if wanted[column] != found[column]:
                changed_columns.append(
                    {"column": f"{table}.{column}", "expected": wanted[column], "actual": found[column]}
                )
        missing_indexes.extend(
            f"{table}.{name}"
            for name in sorted(expected[table]["indexes"] - actual_indexes.get(table, set()))
        )
    return {
        "missing_tables": sorted(expected.keys() - actual.keys()),
        "extra_tables": sorted(actual.keys() - expected.keys()),
        "missing_columns": missing_columns,
        "extra_columns": extra_columns,
        "changed_column_types_or_nullability": changed_columns,
        "missing_index_names": missing_indexes,
        "scope": "table/column presence, column type/nullability, index names only; "
        "defaults, index definitions, foreign keys and runtime behaviour require separate validation",
    }






def audit(connection, database: str, expected_uuid: str, expected: dict) -> dict:
    validate_target(database, expected_uuid, production_readonly=True)
    try:
        with connection.cursor() as cursor:
            cursor.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
            cursor.execute(
                "SELECT DATABASE() AS db, @@server_uuid AS uuid, "
                "@@version AS version, @@port AS port"
            )
            identity = cursor.fetchone()
            if identity["db"] != database or identity["uuid"] != expected_uuid:
                raise ValueError("Database or server UUID mismatch; stopped before content queries")
            cursor.execute(
                "SELECT table_name AS table_name, column_name AS column_name, "
                "column_type AS column_type, is_nullable AS is_nullable "
                "FROM information_schema.columns WHERE table_schema=%s "
                "ORDER BY table_name, ordinal_position", (database,)
            )
            columns = cursor.fetchall()
            cursor.execute(
                "SELECT DISTINCT table_name AS table_name, index_name AS index_name "
                "FROM information_schema.statistics WHERE table_schema=%s", (database,)
            )
            indexes = cursor.fetchall()
            tables = {row["table_name"] for row in columns}
            rows = {}
            for table in (
                "users", "llm_usage_log", "news", "yield_data", "treasury_yield", "credit_curve",
                "futures_position", "research_public_event", "research_event_impact",
                "research_factor_definition", "research_factor_event", "factor_event_study",
                "research_signal_evaluation", "research_forecast_dataset", "research_forecast_model",
                "research_forecast_run", "research_portfolios", "research_risk_runs",
                "research_strategy_versions", "research_formal_backtest_results",
            ):
                if table in tables:
                    cursor.execute(
                        f"SELECT /*+ MAX_EXECUTION_TIME(10000) */ COUNT(*) AS count "
                        f"FROM `{database}`.`{table}`"
                    )
                    rows[table] = cursor.fetchone()["count"]
            queues = {}
            for table in (
                "research_event_analysis_task", "daily_news_summary_tasks",
                "report_generation_tasks", "task_runs", "research_report", "policy_document",
                "research_factor_analysis_task", "research_event_synthesis_task",
            ):
                if any(r["table_name"] == table and r["column_name"] == "status" for r in columns):
                    cursor.execute(
                        f"SELECT /*+ MAX_EXECUTION_TIME(10000) */ status, COUNT(*) AS count "
                        f"FROM `{database}`.`{table}` GROUP BY status"
                    )
                    queues[table] = {str(row["status"]): row["count"] for row in cursor.fetchall()}
            result = {
                "checked_at_utc": datetime.now(UTC).isoformat(),
                "identity": identity,
                "mode": "read_only_transaction_rollback",
                "database_writes_executed": 0,
                "table_count": len(tables),
                "column_count": len(columns),
                "schema_comparison": compare_schema(expected, columns, indexes),
                "selected_exact_row_counts": rows,
                "queue_status_counts": queues,
                "readiness": "evidence_only_not_release_approval",
            }
            return result
    finally:
        connection.rollback()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", default=".env")
    parser.add_argument("--database", required=True)
    parser.add_argument("--expected-server-uuid", required=True)
    parser.add_argument("--production-readonly", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    validate_target(args.database, args.expected_server_uuid, args.production_readonly)
    env = {**dotenv_values(args.env_file), **os.environ}
    expected = expected_schema((ROOT / "sql/schema_full.sql").read_text(encoding="utf-8"))
    try:
        with pymysql.connect(
            host=env["MYSQL_HOST"], port=int(env.get("MYSQL_PORT", 3306)),
            user=env["MYSQL_USER"], password=env["MYSQL_PASSWORD"],
            database=args.database, charset="utf8mb4", cursorclass=pymysql.cursors.DictCursor,
            connect_timeout=5, read_timeout=15, write_timeout=10, autocommit=False,
        ) as connection:
            result = audit(connection, args.database, args.expected_server_uuid, expected)
    except pymysql.MySQLError as exc:
        # Do not print connection strings, driver messages, or credential values.
        result = {"status": "audit_failed", "error_type": type(exc).__name__,
                  "errno": exc.args[0] if exc.args and isinstance(exc.args[0], int) else None}
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n")
        raise SystemExit(json.dumps(result)) from None
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8", newline="\n"
    )
    print(json.dumps(result, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    main()
