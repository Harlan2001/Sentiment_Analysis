from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from backend.agent import agent_loop


@pytest.mark.asyncio
@pytest.mark.parametrize("fail", [False, True])
async def test_stream_retains_provider_headers_partial_usage_and_closes(monkeypatch, fail):
    rows = []
    monkeypatch.setattr(agent_loop, "log_llm_usage", lambda **row: rows.append(row))

    class Stream:
        response = SimpleNamespace(headers={"x-request-id": "development_test_provider"})
        closed = False

        def __aiter__(self):
            return self.generate()

        async def generate(self):
            yield SimpleNamespace(
                id="completion-only",
                usage=SimpleNamespace(prompt_tokens=25, completion_tokens=5, total_tokens=30),
            )
            if fail:
                raise RuntimeError("development_test stream disconnected")

        async def close(self):
            self.closed = True

    stream = Stream()
    client = MagicMock()
    client.with_options.return_value = client
    client.chat.completions.create = AsyncMock(return_value=stream)

    async def consume():
        async for chunk in agent_loop._request_stream(
            client, _audit_owner={"username": "development_test", "model_name": "m"}, model="p"
        ):
            if not fail:
                agent_loop._log_token(chunk.usage, provider_model="p")

    if fail:
        with pytest.raises(RuntimeError):
            await consume()
    else:
        await consume()
    assert len(rows) == 1 and rows[0]["success"] is (not fail)
    assert rows[0]["response"]["_request_id"] == "development_test_provider"
    assert rows[0]["response"]["usage"]["total_tokens"] == 30
    assert stream.closed


@pytest.mark.asyncio
async def test_successful_stream_without_usage_is_recorded_unknown(monkeypatch):
    rows = []
    monkeypatch.setattr(agent_loop, "log_llm_usage", lambda **row: rows.append(row))

    class Stream:
        response = SimpleNamespace(headers={})

        def __aiter__(self):
            return self.generate()

        async def generate(self):
            if False:
                yield None

    client = MagicMock()
    client.with_options.return_value = client
    client.chat.completions.create = AsyncMock(return_value=Stream())
    async for _ in agent_loop._request_stream(
        client, _audit_owner={"username": "development_test", "model_name": "m"}, model="p"
    ):
        pass
    assert len(rows) == 1 and rows[0]["response"]["usage"] is None
    assert rows[0]["response"]["_request_id"] is None


@pytest.mark.asyncio
async def test_stream_close_failure_is_one_failed_record_not_success_plus_failure(monkeypatch):
    rows = []
    monkeypatch.setattr(agent_loop, "log_llm_usage", lambda **row: rows.append(row))

    class Stream:
        response = SimpleNamespace(headers={})

        def __aiter__(self):
            return self.generate()

        async def generate(self):
            if False:
                yield None

        async def close(self):
            raise RuntimeError("development_test close failure")

    client = MagicMock()
    client.with_options.return_value = client
    client.chat.completions.create = AsyncMock(return_value=Stream())
    with pytest.raises(RuntimeError):
        async for _ in agent_loop._request_stream(
            client, _audit_owner={"username": "development_test", "model_name": "m"}, model="p"
        ):
            pass
    assert len(rows) == 1 and not rows[0]["success"]
