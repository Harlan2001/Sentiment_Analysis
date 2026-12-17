"""Explicit P4 test-only plan, no LLM, default read-only dry-run."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description="P4 *_test 事件研究，默认 dry-run")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    from backend.common.database import DatabaseConfig, init_database
    from backend.config.config import MYSQL_CONFIG
    from backend.repositories.event_study_repository import EventStudyRepository, StudyPlan

    if not MYSQL_CONFIG["database"].endswith("_test"):
        raise SystemExit("P4 只允许明确的 *_test")
    plan = StudyPlan.model_validate_json(Path(args.plan).read_text(encoding="utf-8"))
    init_database(DatabaseConfig(**MYSQL_CONFIG), max_connections=3)
    result = EventStudyRepository().run(plan, execute=args.execute)
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "applications"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
