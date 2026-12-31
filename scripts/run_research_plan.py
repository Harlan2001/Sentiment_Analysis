"""在测试库运行事件研究或预测资格核验，两个步骤使用同一份 StudyPlan。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("event-study", "forecast-admission"))
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="将结果写入测试库，默认只读")
    args = parser.parse_args()

    from backend.common.database import DatabaseConfig, init_database
    from backend.config.config import MYSQL_CONFIG
    from backend.repositories.event_study_repository import EventStudyRepository, StudyPlan
    from backend.repositories.forecast_admission_repository import ForecastAdmissionRepository

    if not MYSQL_CONFIG["database"].endswith("_test"):
        raise SystemExit("研究计划仅允许连接显式指定的 *_test 数据库")

    plan = StudyPlan.model_validate_json(args.plan.read_bytes())
    init_database(DatabaseConfig(**MYSQL_CONFIG), max_connections=3)
    if args.stage == "event-study":
        repository, detail = EventStudyRepository(), "applications"
    else:
        repository, detail = ForecastAdmissionRepository(), "versions"
    result = repository.run(plan, execute=args.execute)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: v for k, v in result.items() if k != detail}, ensure_ascii=False))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main()
