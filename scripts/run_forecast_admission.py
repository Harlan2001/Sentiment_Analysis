"""P5 explicit persisted-P4 test plan; no training without admission, default dry-run."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main():
    parser = argparse.ArgumentParser(description="P5 16标的/三期限资格，默认只读，仅 *_test")
    parser.add_argument("--plan", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    from backend.common.database import DatabaseConfig, init_database
    from backend.config.config import MYSQL_CONFIG
    from backend.repositories.event_study_repository import StudyPlan
    from backend.repositories.forecast_admission_repository import ForecastAdmissionRepository

    if not MYSQL_CONFIG["database"].endswith("_test"):
        raise SystemExit("P5 仅允许 *_test")
    plan = StudyPlan.model_validate_json(Path(args.plan).read_text(encoding="utf-8"))
    init_database(DatabaseConfig(**MYSQL_CONFIG), max_connections=3)
    result = ForecastAdmissionRepository().run(plan, execute=args.execute)
    Path(args.output).write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k != "versions"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
