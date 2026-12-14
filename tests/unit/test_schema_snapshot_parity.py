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
