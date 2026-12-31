"""Run the real Bash wrappers against a fake docker binary; no daemon/DB/SSH used."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BASH = shutil.which("bash") if os.name != "nt" else "C:/Program Files/Git/bin/bash.exe"


@pytest.mark.parametrize("target", ["bigfrontend", "saas"])
@pytest.mark.parametrize("exit_code", [0, 7])
def test_fallback_submits_tasks_and_preserves_failure_exit(tmp_path, target, exit_code):
    if not BASH or not Path(BASH).is_file():
        pytest.skip("Bash runtime unavailable")
    binary = tmp_path / "bin"
    binary.mkdir()
    docker = binary / "docker"
    docker.write_text(
        '#!/bin/bash\nprintf "%s\\n" "$@" > "$CAPTURE"\nexit "$FAKE_EXIT"\n',
        encoding="utf-8",
        newline="\n",
    )
    docker.chmod(0o755)
    capture = tmp_path / "args.txt"
    log = tmp_path / "logs" / "fallback.log"
    env = {
        **os.environ,
        "PATH": str(binary) + os.pathsep + os.environ["PATH"],
        "WORKDIR": tmp_path.as_posix(),
        "LOG_FILE": log.as_posix(),
        "CAPTURE": capture.as_posix(),
        "FAKE_EXIT": str(exit_code),
    }
    script = ROOT / "scripts/deploy" / f"analysis_fallback_{target}.sh"
    result = subprocess.run([BASH, script.as_posix()], env=env, capture_output=True, text=True)
    assert result.returncode == exit_code, result.stderr
    args = capture.read_text().splitlines()
    assert args[:8] == [
        "compose",
        "exec",
        "-T",
        "backend",
        "/app/.venv/bin/python",
        "-m",
        "backend.analysis.analyzer_runner",
        "--execute",
    ]
    assert args[8] == "--idempotency-key"
    assert re.fullmatch(r"analysis-fallback-\d{4}-\d{2}-\d{2}", args[9])
    assert args[10:] == ["--mode", "model_missing", "--batch-size", "20"]
    output = log.read_text()
    assert ("Analysis fallback submitted." in output) == (exit_code == 0)
    if exit_code:
        assert "failed with exit code 7" in output
