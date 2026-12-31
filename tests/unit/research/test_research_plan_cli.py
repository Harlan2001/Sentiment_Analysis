import json
import sys
from unittest.mock import Mock

import pytest

from backend.config.config import MYSQL_CONFIG
from backend.repositories.event_study_repository import EventStudyRepository, StudyPlan
from backend.repositories.forecast_admission_repository import ForecastAdmissionRepository
from scripts.run_research_plan import main
from tests.unit.research.test_event_study import BASE, calendar


@pytest.mark.parametrize(
    "stage,detail", [("event-study", "applications"), ("forecast-admission", "versions")]
)
@pytest.mark.parametrize("execute", [False, True])
def test_research_plan_dispatch_and_output(tmp_path, monkeypatch, capsys, stage, detail, execute):
    plan = StudyPlan(
        application_ids=[1],
        validation_cutoff_at=BASE,
        expected_server_uuid="unit",
        snapshot_key="fixture",
        calendars={"ust": calendar()},
    )
    source = tmp_path / "plan.json"
    source.write_text(plan.model_dump_json(), encoding="utf-8")
    output = tmp_path / "result.json"
    monkeypatch.setitem(MYSQL_CONFIG, "database", "research_test")
    monkeypatch.setattr("backend.common.database.init_database", Mock())
    study, admission = Mock(), Mock()
    monkeypatch.setattr(EventStudyRepository, "run", study)
    monkeypatch.setattr(ForecastAdmissionRepository, "run", admission)
    selected, other = (study, admission) if stage == "event-study" else (admission, study)
    result = {"writes": int(execute), detail: [{"id": 1}]}
    selected.return_value = result
    args = ["run_research_plan", stage, "--plan", str(source), "--output", str(output)]
    monkeypatch.setattr(sys, "argv", args + (["--execute"] if execute else []))

    main()

    selected.assert_called_once_with(plan, execute=execute)
    other.assert_not_called()
    assert json.loads(output.read_text(encoding="utf-8")) == result
    assert json.loads(capsys.readouterr().out) == {"writes": int(execute)}


@pytest.mark.parametrize("stage", ["event-study", "forecast-admission"])
def test_refuse_non_test_database_before_opening_plan_or_pool(tmp_path, monkeypatch, stage):
    initialize = Mock()
    output = tmp_path / "result.json"
    monkeypatch.setitem(MYSQL_CONFIG, "database", "production")
    monkeypatch.setattr("backend.common.database.init_database", initialize)
    monkeypatch.setattr(
        sys, "argv", ["run_research_plan", stage, "--plan", "unused", "--output", str(output)]
    )
    with pytest.raises(SystemExit, match="_test"):
        main()
    initialize.assert_not_called()
    assert not output.exists()
