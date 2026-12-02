"""Delivery boundaries for the account-scoped home layout feature."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_home_layout_migration_is_not_picked_up_by_startup_glob():
    startup_migrations = {path.name for path in (ROOT / "sql").glob("*_workbench_*.sql")}
    assert "033_home_layout.sql" not in startup_migrations


def test_home_layout_is_not_an_automatic_agent_tool():
    bundled = json.loads((ROOT / "backend/agent/data/openapi.json").read_text(encoding="utf-8"))
    assert "/sapi/workbench/home/layout" not in bundled.get("paths", {})


def test_schema_snapshot_contains_home_layout_table():
    snapshot = (ROOT / "sql/schema_full.sql").read_text(encoding="utf-8")
    assert "DROP TABLE IF EXISTS `workbench_home_layouts`;" in snapshot
    assert "CREATE TABLE `workbench_home_layouts`" in snapshot
