import os
import subprocess
import sys
from pathlib import Path

import pytest

from scripts.news_pipeline_fixture import connection_config


@pytest.mark.parametrize("application,test_db", [("production", "fixture_test"), ("fixture", "fixture"), ("", "")])
def test_fixture_refuses_missing_mismatched_or_non_test_targets(monkeypatch, application, test_db):
    monkeypatch.setenv("MYSQL_DATABASE", application)
    monkeypatch.setenv("MYSQL_TEST_DATABASE", test_db)
    with pytest.raises(ValueError):
        connection_config()


def test_fixture_uses_only_explicit_test_connection(monkeypatch):
    for key, value in {"MYSQL_DATABASE": "fixture_test", "MYSQL_TEST_DATABASE": "fixture_test",
                       "MYSQL_HOST": "127.0.0.1", "MYSQL_PORT": "13306", "MYSQL_USER": "fixture",
                       "MYSQL_PASSWORD": "dummy"}.items():
        monkeypatch.setenv(key, value)
    assert connection_config()["database"] == "fixture_test"


@pytest.mark.parametrize("target", ["", "production", "fixture_test;invalid"])
def test_e2e_launcher_refuses_target_before_loading_local_configuration(target):
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run([sys.executable, str(root / "scripts/run_e2e_backend.py")],
                            env={**os.environ, "MYSQL_TEST_DATABASE": target},
                            capture_output=True, text=True)
    assert result.returncode != 0
    assert "[E2E refused]" in result.stderr
    assert "Starting" not in result.stdout
