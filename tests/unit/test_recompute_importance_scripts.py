"""Run the real Bash wrappers against a fake docker binary; no daemon/DB/SSH used."""

import os
import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash") if os.name != "nt" else "C:/Program Files/Git/bin/bash.exe"


@pytest.mark.parametrize("target", ["bigfrontend", "saas"])
@pytest.mark.parametrize("exit_code", [0, 7])
def test_wrapper_executes_v2_and_preserves_failure_exit(tmp_path, target, exit_code):
    if not BASH or not Path(BASH).is_file():
        pytest.skip("Bash runtime unavailable")
    binary = tmp_path / "bin"
    binary.mkdir()
    docker = binary / "docker"
    docker.write_text('#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE"\nexit "$FAKE_EXIT"\n', encoding="utf-8", newline="\n")
    docker.chmod(0o755)
    capture = tmp_path / "args.txt"
    log = tmp_path / "logs" / "importance.log"
    env = {**os.environ, "PATH": str(binary) + os.pathsep + os.environ["PATH"],
           "WORKDIR": tmp_path.as_posix(), "LOG_FILE": log.as_posix(),
           "CAPTURE": capture.as_posix(), "FAKE_EXIT": str(exit_code)}
    script = ROOT / "scripts/deploy" / f"recompute_importance_{target}.sh"
    result = subprocess.run([BASH, script.as_posix()], env=env, capture_output=True, text=True)
    assert result.returncode == exit_code, result.stderr
    assert capture.read_text().splitlines() == [
        "compose", "exec", "-T", "backend", "/app/.venv/bin/python", "-m",
        "scripts.recompute_news_importance", "--window", "30", "--execute",
    ]
    output = log.read_text()
    assert "Starting news importance recompute" in output
    assert ("completed successfully" in output) == (exit_code == 0)
    if exit_code:
        assert "failed with exit code 7" in output


@pytest.mark.parametrize("execute", [False, True])
def test_cli_defaults_to_preview_and_requires_explicit_write(monkeypatch, execute):
    from scripts.deploy import recompute_news_importance as cli

    initialize = Mock()
    calculate = Mock(return_value={"failed": 0, "written": int(execute)})
    monkeypatch.setattr(cli, "init_database", initialize)
    monkeypatch.setattr(cli, "score_all", calculate)
    monkeypatch.setattr(sys, "argv", ["recompute", "--all", *(["--execute"] if execute else [])])
    cli.main()
    assert calculate.call_args.kwargs["dry_run"] is not execute
    assert calculate.call_args.kwargs["start_time"] == "2026-11-22T00:00:00"
    assert calculate.call_args.kwargs["version"] == "multi_asset_v2"


def test_server_bundle_layout_imports_actual_cli_without_database_access(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "__init__.py").write_text("", encoding="utf-8")
    shutil.copyfile(ROOT / "scripts/deploy/recompute_news_importance.py", scripts / "recompute_news_importance.py")
    result = subprocess.run([sys.executable, "-m", "scripts.recompute_news_importance", "--help"],
                            cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"},
                            capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    assert "--execute" in result.stdout and "--dry-run" in result.stdout
