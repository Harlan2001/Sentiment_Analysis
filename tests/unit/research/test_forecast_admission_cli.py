import json
import runpy
import sys

import pytest


@pytest.mark.parametrize("execute", [False, True])
def test_explicit_test_cli_preserves_dry_run_and_output(monkeypatch, tmp_path, execute):
    calls = []
    manifest = tmp_path / "plan.json"
    manifest.write_text("{}", encoding="utf-8")
    output = tmp_path / "result.json"
    monkeypatch.setattr(
        "backend.repositories.event_study_repository.StudyPlan.model_validate_json",
        lambda _: object(),
    )
    monkeypatch.setattr("backend.common.database.init_database", lambda *a, **k: None)
    monkeypatch.setattr(
        "backend.repositories.forecast_admission_repository.ForecastAdmissionRepository.run",
        lambda self, p, **k: calls.append(k) or {"versions": [], "writes": 0},
    )
    monkeypatch.setattr(
        sys,
        "argv",
        ["run_forecast_admission.py", "--plan", str(manifest), "--output", str(output)]
        + (["--execute"] if execute else []),
    )
    runpy.run_path("scripts/run_forecast_admission.py", run_name="__main__")
    assert calls == [{"execute": execute}]
    assert json.loads(output.read_text(encoding="utf-8"))["writes"] == 0


def test_cli_refuses_non_test_configuration(monkeypatch, tmp_path):
    from backend.config.config import MYSQL_CONFIG

    monkeypatch.setitem(MYSQL_CONFIG, "database", "Sentiment_analysis")
    monkeypatch.setattr(
        sys,
        "argv",
        ["run_forecast_admission.py", "--plan", "unused", "--output", str(tmp_path / "out")],
    )
    with pytest.raises(SystemExit, match="_test"):
        runpy.run_path("scripts/run_forecast_admission.py", run_name="__main__")
