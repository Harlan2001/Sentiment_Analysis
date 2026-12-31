"""验证应用启动参数和请求追踪标识，不启动真实服务。"""

import runpy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.common.request_trace import RequestTraceMiddleware, request_context
from backend.task_execution.dispatcher import AITaskDispatcher


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "incoming,reuse",
    [(b"bad\nsecret", False), (b"z" * 32, False), (b"0123456789abcdef" * 2, True)],
)
async def test_request_id_is_shared_with_audit_and_restored_after_response(incoming, reuse, caplog):
    seen = []

    async def app(scope, receive, send):
        seen.append(request_context.get())
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"x-request-id", b"replace-me"), (b"other", b"preserved")],
            }
        )

    messages = []

    async def send(message):
        messages.append(message)

    with caplog.at_level("INFO"):
        await RequestTraceMiddleware(app)(
            {
                "type": "http",
                "method": "GET",
                "client": None,
                "headers": [
                    (b"x-request-id", incoming),
                    (b"authorization", b"Bearer secret"),
                ],
                "query_string": b"api_key=secret",
            },
            None,
            send,
        )
    assert not caplog.records
    headers = messages[0]["headers"]
    assert (b"other", b"preserved") in headers
    assert [v for k, v in headers if k == b"x-request-id"] == [seen[0].encode()]
    assert len(seen[0]) == 32
    assert (seen[0].encode() == incoming) is reuse
    assert request_context.get() is None


async def test_request_id_is_restored_on_exception():
    async def fail(scope, receive, send):
        assert request_context.get() is not None
        raise RuntimeError("request failed")

    with pytest.raises(RuntimeError, match="request failed"):
        await RequestTraceMiddleware(fail)({"type": "http"}, None, None)
    assert request_context.get() is None


def test_worker_usage_context_is_restored_on_failure(monkeypatch):
    dispatcher = AITaskDispatcher()

    def fail(handle):
        assert request_context.get() == "task:daily_news:development_test:run:7"
        raise RuntimeError("development_test")

    monkeypatch.setattr(dispatcher, "_execute_sync_work", fail)
    with pytest.raises(RuntimeError):
        dispatcher._execute_sync(
            SimpleNamespace(task_type="daily_news", domain_id="development_test", run_id=7)
        )
    assert request_context.get() is None


@pytest.mark.parametrize(("reload_value", "expected"), [("", False), ("true", True)])
def test_main_exports_app_and_runs_uvicorn(monkeypatch, reload_value, expected):
    import uvicorn

    from backend.app import app

    start = Mock()
    monkeypatch.setattr(uvicorn, "run", start)
    monkeypatch.setenv("UVICORN_RELOAD", reload_value)
    entry = Path(__file__).resolve().parents[2] / "main.py"
    loaded = runpy.run_path(str(entry), run_name="__main__")
    assert loaded["app"] is app
    start.assert_called_once()
    assert start.call_args.args == ("main:app",)
    assert start.call_args.kwargs["reload"] is expected
    assert start.call_args.kwargs["port"] == 8000
    assert set(start.call_args.kwargs) == {"host", "port", "reload", "log_config"}
