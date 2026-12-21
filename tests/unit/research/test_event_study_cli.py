import json
import runpy
import sys

import pytest

from backend.repositories.event_study_repository import StudyPlan
from tests.unit.research.test_event_study import BASE, calendar


@pytest.mark.parametrize("execute", [False, True])
def test_cli_defaults_read_only_and_requires_explicit_execution(tmp_path, monkeypatch, execute):
    plan = StudyPlan(
        application_ids=[1],
        validation_cutoff_at=BASE,
        expected_server_uuid="unit",
        snapshot_key="labelled-fixture",
        calendars={"ust": calendar()},
    )
    path = tmp_path / "plan.json"
    path.write_text(plan.model_dump_json(), encoding="utf-8")
    output = tmp_path / "result.json"
    calls = []
    monkeypatch.setattr("backend.common.database.init_database", lambda *a, **k: None)
    monkeypatch.setattr(
        "backend.repositories.event_study_repository.EventStudyRepository.run",
        lambda self, p, **k: calls.append(k) or {"applications": [], "writes": 0},
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["run_event_study.py", "--plan", str(path), "--output", str(output)]
        + (["--execute"] if execute else []),
    )
    runpy.run_path("scripts/run_event_study.py", run_name="__main__")
    assert calls == [{"execute": execute}]
    assert json.loads(output.read_text(encoding="utf-8"))["writes"] == 0


def test_cli_refuses_production_config_before_initialization(tmp_path, monkeypatch):
    from backend.config.config import MYSQL_CONFIG

    monkeypatch.setitem(MYSQL_CONFIG, "database", "Sentiment_analysis")
    monkeypatch.setattr(
        sys, "argv", ["run_event_study.py", "--plan", "unused", "--output", str(tmp_path / "out")]
    )
    with pytest.raises(SystemExit, match="_test"):
        runpy.run_path("scripts/run_event_study.py", run_name="__main__")
