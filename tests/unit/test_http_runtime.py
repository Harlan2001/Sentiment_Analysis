import pytest

from backend.common.http_runtime import server_keepalive_seconds


def test_idle_lifetime_contract_has_margin_without_changing_request_deadline(monkeypatch):
    monkeypatch.delenv("UVICORN_TIMEOUT_KEEP_ALIVE", raising=False)
    assert server_keepalive_seconds() == 10
    monkeypatch.setenv("UVICORN_TIMEOUT_KEEP_ALIVE", "5")
    with pytest.raises(ValueError):
        server_keepalive_seconds()
