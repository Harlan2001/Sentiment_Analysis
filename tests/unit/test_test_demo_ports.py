import errno
import socket
import sys
from unittest.mock import MagicMock

import pytest

from scripts import run_test_demo as demo


def test_occupied_port_explains_existing_demo_and_does_not_stop_it():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        with pytest.raises(RuntimeError, match=f"演示端口 {port} 已被占用") as error:
            demo.require_free(port)
        assert "http://127.0.0.1:5180/info" in str(error.value)
        assert listener.getsockname()[1] == port


def test_other_socket_failures_are_not_reported_as_port_conflicts(monkeypatch):
    sock = MagicMock()
    sock.__enter__.return_value.bind.side_effect = OSError(errno.EACCES, "denied")
    monkeypatch.setattr(demo.socket, "socket", lambda: sock)
    with pytest.raises(OSError) as error:
        demo.require_free(8013)
    assert error.value.errno == errno.EACCES


def test_port_preflight_stops_before_database_access_or_process_start(monkeypatch):
    monkeypatch.setattr(sys, "argv", ["run_test_demo.py", "--no-browser"])
    configure = MagicMock()
    start = MagicMock()
    monkeypatch.setattr(demo, "configure", configure)
    monkeypatch.setattr(demo.subprocess, "Popen", start)
    monkeypatch.setattr(demo, "require_free", MagicMock(side_effect=RuntimeError("occupied")))
    with pytest.raises(RuntimeError, match="occupied"):
        demo.main()
    configure.assert_not_called()
    start.assert_not_called()


def test_demo_uses_its_own_snapshot_only_while_serving(tmp_path, monkeypatch):
    import uvicorn

    from backend.routers import market_data

    app = MagicMock()
    monkeypatch.setattr(sys, "argv", ["run_test_demo.py", "--backend-only"])
    monkeypatch.setattr(demo, "ROOT", tmp_path)
    monkeypatch.setattr(demo, "configure", lambda: {})
    monkeypatch.setattr("backend.app.app", app)
    monkeypatch.setattr(
        "backend.repositories.project_management_repository.ProjectManagementRepository.from_environment",
        MagicMock(),
    )

    def serve(*args, **kwargs):
        assert market_data.VALIDATION_SNAPSHOT_KEY == "management-four-assets-20261218"
        assert kwargs["lifespan"] == "off"

    runner = MagicMock(side_effect=serve)
    monkeypatch.setattr(uvicorn, "run", runner)
    demo.main()
    runner.assert_called_once()
    assert market_data.VALIDATION_SNAPSHOT_KEY == "t05-four-assets-20261215"
