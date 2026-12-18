"""Windows lifecycle test with dummy processes; no database or services."""
import ctypes
import json
import os
import subprocess
import sys
import time
from ctypes import wintypes

import pytest

from scripts.run_test_demo import ROOT


@pytest.mark.skipif(os.name != "nt", reason="Windows terminal lifecycle")
def test_closing_parent_terminates_supervisor_and_hidden_child(tmp_path):
    ready = tmp_path / "ready.json"
    supervisor = (
        "from scripts.demo_process_lifetime import bind_to_parent_terminal; "
        "import subprocess, sys, time, json, os; from pathlib import Path; "
        "bind_to_parent_terminal(int(sys.argv[1])); "
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], "
        "creationflags=subprocess.CREATE_NO_WINDOW); "
        f"Path({str(ready)!r}).write_text(json.dumps("
        "{'supervisor': os.getpid(), 'child': child.pid})); time.sleep(60)"
    )
    launcher_code = (
        "import subprocess, sys, time, os; "
        f"subprocess.Popen([sys.executable, '-c', {supervisor!r}, str(os.getpid())], "
        "creationflags=subprocess.CREATE_NO_WINDOW); time.sleep(60)"
    )
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handles = []
    # Avoid the venv redirector: kill the actual owning process, like PowerShell.
    launcher = subprocess.Popen([sys._base_executable, "-c", launcher_code], cwd=ROOT)
    try:
        deadline = time.monotonic() + 15
        while not ready.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        assert ready.exists(), "dummy demo failed to initialize containment"
        for pid in json.loads(ready.read_text()).values():
            handle = kernel.OpenProcess(0x00100000, False, pid)
            assert handle, "dummy process exited before shutdown was tested"
            handles.append(handle)
        launcher.kill()  # Equivalent to the owning PowerShell being closed.
        launcher.wait(timeout=5)
        for handle in handles:
            assert kernel.WaitForSingleObject(handle, 5000) == 0
    finally:
        if launcher.poll() is None:
            subprocess.run(["taskkill", "/PID", str(launcher.pid), "/T", "/F"],
                           capture_output=True, check=False)
            launcher.wait(timeout=5)
        for handle in handles:
            kernel.CloseHandle(handle)
