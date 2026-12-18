from types import SimpleNamespace

import pytest

from backend.common.request_trace import RequestTraceMiddleware, request_context
from backend.task_execution.dispatcher import AITaskDispatcher
from scripts.migrate_llm_usage_audit import migrate


@pytest.mark.asyncio
async def test_correlation_rejects_untrusted_id_and_never_logs_headers_or_query(
    monkeypatch, caplog
):
    monkeypatch.setenv("HTTP_CONNECTION_DIAGNOSTICS", "true")

    async def app(scope, receive, send):
        assert len(request_context.get()) == 32
        await send({"type": "http.response.start", "status": 200, "headers": []})

    messages = []

    async def send(message):
        messages.append(message)

    with caplog.at_level("INFO", logger="http_connection_trace"):
        await RequestTraceMiddleware(app)(
            {
                "type": "http",
                "method": "GET",
                "client": None,
                "headers": [
                    (b"x-request-id", b"bad\nsecret"),
                    (b"authorization", b"Bearer secret"),
                ],
                "query_string": b"api_key=secret",
            },
            None,
            send,
        )
    assert "secret" not in caplog.text
    assert dict(messages[0]["headers"])[b"x-request-id"] != b"bad\nsecret"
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


def test_migration_checks_actual_database_before_any_ddl():
    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def execute(self, sql):
            assert sql == "SELECT DATABASE()"

        def fetchone(self):
            return ("Sentiment_analysis",)

    with pytest.raises(RuntimeError):
        migrate(SimpleNamespace(cursor=lambda: Cursor()))
