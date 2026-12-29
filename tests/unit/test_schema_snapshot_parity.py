"""权威测试快照的完整性守卫。"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "sql" / "schema_full.sql"


def _table_ddl(schema: str, table: str) -> str:
    match = re.search(
        rf"CREATE TABLE `{re.escape(table)}` \(.*?\n\) ENGINE=[^;]+;",
        schema,
        re.DOTALL,
    )
    assert match, f"缺少建表语句: {table}"
    return match.group(0)


def test_snapshot_uses_mysql57_compatible_collation():
    schema = SCHEMA_PATH.read_text(encoding="utf-8")

    assert "utf8mb4_0900_ai_ci" not in schema
    for table in (
        "dashboard_metric_cache",
        "dashboard_snapshot",
        "user_behavior_profile",
        "user_page_view",
        "user_session",
    ):
        assert "COLLATE=utf8mb4_unicode_ci" in _table_ddl(schema, table)


def test_snapshot_contains_saas_missing_columns_and_index():
    schema = SCHEMA_PATH.read_text(encoding="utf-8")

    strategy_messages = _table_ddl(schema, "ai_strategy_messages")
    assert "`validation_json` json DEFAULT NULL" in strategy_messages

    research_report = _table_ddl(schema, "research_report")
    for column in (
        "asset_class",
        "target_products",
        "analyst_name",
        "wechat_article_id",
        "report_factor_ids",
    ):
        assert f"`{column}`" in research_report
    assert "KEY `idx_asset_class` (`asset_class`)" in research_report


def test_snapshot_project_role_enum_uses_current_values():
    ddl = _table_ddl(SCHEMA_PATH.read_text(encoding="utf-8"), "workbench_project_members")

    assert "`role` enum('manager','editor')" in ddl


def test_snapshot_removed_unused_legacy_tables():
    schema = SCHEMA_PATH.read_text(encoding="utf-8")

    for table in ("news_vectors", "checkpoints", "workbench_users", "workbench_workspaces"):
        assert f"CREATE TABLE `{table}`" not in schema


def test_p3_task_schema_and_impact_version_key_match_incremental_migration():
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    migration = (ROOT / "sql/043_p3_pipeline_tasks.sql").read_text(encoding="utf-8")
    task = _table_ddl(schema, "research_factor_analysis_task")
    assert task in migration.replace("CREATE TABLE IF NOT EXISTS", "CREATE TABLE")
    for field in ("task_key", "p2_run_id", "context_sha256", "owner_username", "queued_at",
                  "lease_token", "lease_expires_at", "active_run_id", "retry_count"):
        assert f"`{field}`" in task
    event = _table_ddl(schema, "research_factor_event")
    index = next(line for line in event.splitlines() if "uk_research_factor_event_dedup" in line)
    assert "`impact_assessment_id`" in index
    assert "DROP TABLE" not in migration


def test_synthesis_task_and_result_schema_matches_migration():
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    migration = (ROOT / "sql/044_event_synthesis_tasks.sql").read_text(encoding="utf-8")
    ddl = _table_ddl(schema, "research_event_synthesis_task")
    assert ddl in migration.replace("CREATE TABLE IF NOT EXISTS", "CREATE TABLE")
    for field in ("p2_run_id", "p3_task_id", "result_json", "data_cutoff_at", "task_key",
                  "lease_token", "lease_expires_at", "active_run_id", "retry_count"):
        assert f"`{field}`" in ddl
    assert "DROP TABLE" not in migration
