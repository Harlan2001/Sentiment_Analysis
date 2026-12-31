from __future__ import annotations

import asyncio
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import openai
import pytest
from tenacity import wait_none

from backend.analysis.analyzer_runner import NewsAnalyzerRunner
from backend.analysis.batch_policy import NEWS_FLOOR, BatchPolicy, NewsCursor, initial_checkpoint
from backend.common.db_news import NewsQueries
from backend.common.llm_budget import BatchStopped, RequestBudget, current_budget, request_budget
from backend.repositories.analysis_batch_repository import BatchBusy


class MemoryLedger:
    def __init__(self):
        self.jobs = {}
        self.locks = set()
        self.writes = 0
        self.events = []
        self.stopped = False

    @contextmanager
    def locked(self, resource):
        if resource in self.locks:
            raise BatchBusy()
        self.locks.add(resource)
        try:
            yield None, resource
        finally:
            self.locks.remove(resource)

    def read_job(self, key):
        job = self.jobs.get(key)
        return {"payload_json": {"policy": job.policy.to_dict()}} if job else None

    def open(self, conn, name, key, policy, *, resume, lease_seconds):
        old = self.jobs.get(key)
        if old:
            assert old.policy.fingerprint == policy.fingerprint
            old.replayed = old.status.startswith("completed")
            if not old.replayed and not resume:
                raise ValueError("resume required")
            return old
        job = SimpleNamespace(run_id=1, state=initial_checkpoint(policy), replayed=False,
                              policy=policy, status="running", lock=name)
        self.jobs[key] = job
        return job

    def stop_requested(self, session):
        return self.stopped

    def save(self, session, *, lease_seconds, status="running", event=None):
        self.writes += 1
        session.status = status
        if event:
            self.events.append(deepcopy(event))


class MemoryNews:
    def __init__(self):
        self.rows = [
            {"news_id": n, "pub_time": datetime(2026, 9, 14, 12)} for n in range(1, 7)
        ]
        self.models = {(6, "glm"), (5, "deepseek")}
        self.queries = []

    def get_analysis_exists(self, news_id, model):
        return (news_id, model) in self.models

    def get_pending_news_by_mode(self, mode, *, limit, start_time, end_time, news_ids, model_name, cursor=None):
        self.queries.append(limit)
        rows = [r for r in self.rows if str(r["pub_time"]) >= str(start_time) and str(r["pub_time"]) <= str(end_time)]
        if news_ids:
            rows = [r for r in rows if r["news_id"] in news_ids]
        if mode == "model_missing":
            rows = [r for r in rows if (r["news_id"], model_name) not in self.models]
        if cursor:
            rows = [r for r in rows if (str(r["pub_time"]), r["news_id"]) < (cursor.pub_time, cursor.news_id)]
        return sorted(rows, key=lambda r: (r["pub_time"], r["news_id"]), reverse=True)[:limit]


def runner(ledger=None, news=None):
    batch = NewsAnalyzerRunner(model_name="deepseek", repository=ledger or MemoryLedger())
    batch.db_ops = news or MemoryNews()
    batch.called = []

    async def process(news_id, force_restart=False):
        batch.called.append((news_id, force_restart))
        batch.db_ops.models.add((news_id, "deepseek"))
        return {"news_id": news_id, "status": "success"}
    batch._process_single_news = process
    return batch


EXECUTE = dict(dry_run=False, idempotency_key="unit-batch", max_cost_cny="1",
               input_cny_per_million="1", output_cny_per_million="1")


@pytest.mark.parametrize("dry_run", [True, False])
@pytest.mark.asyncio
async def test_unknown_model_never_falls_back_or_creates_a_job(dry_run):
    batch = runner()
    batch.model_name = "deepseek-typo"
    with pytest.raises(ValueError):
        await batch.run(**{**EXECUTE, "dry_run": dry_run})
    assert not batch.repository.jobs and not batch.called and not batch.db_ops.queries


@pytest.mark.parametrize("options", [{"limit": 0}, {"batch_size": 0}, {"max_failure_rate": 2},
                                      {"max_cost_cny": "NaN"}, {"max_cost_cny": "invalid"},
                                      {"end_time": "2026-01-01"}])
def test_policy_rejects_unbounded_or_invalid_inputs(options):
    with pytest.raises(ValueError):
        BatchPolicy("deepseek", **options)


def test_policy_clamps_floor_and_rejects_invalid_cursor():
    policy = BatchPolicy("deepseek", start_time="2020-01-01")
    assert policy.start_time == str(NEWS_FLOOR)
    with pytest.raises(ValueError):
        NewsCursor("2026-09-13", 1)
    with pytest.raises(ValueError):
        NewsCursor("2026-09-14T00:00:00+08:00", 1)


def test_query_targets_current_model_descending_and_parameterizes_cursor(monkeypatch):
    cursor = MagicMock()
    cursor.__enter__.return_value = cursor
    cursor.fetchall.return_value = [(10, datetime(2026, 9, 14))]
    connection = MagicMock()
    connection.cursor.return_value = cursor
    context = MagicMock()
    context.__enter__.return_value = connection
    monkeypatch.setattr("backend.common.db_news.get_db_connection", lambda: context)
    rows = NewsQueries.get_pending_news_by_mode("model_missing", limit=2, start_time="2020-01-01",
        model_name="deepseek", cursor=NewsCursor("2026-09-15", 20))
    sql, params = cursor.execute.call_args.args
    assert "a.model = %s" in sql and "n.pub_time DESC, n.id DESC" in sql
    assert params == (NEWS_FLOOR, "deepseek", "2026-09-15", "2026-09-15", 20, 2)
    assert rows[0]["news_id"] == 10
    assert cursor.execute.call_args_list[0].args == ("START TRANSACTION READ ONLY",)


@pytest.mark.asyncio
async def test_default_dry_run_is_read_only_and_pages_once():
    batch = runner()
    result = await batch.run(limit=4, batch_size=2)
    assert [r["news_id"] for r in result["selected"]] == [6, 4, 3, 2]
    assert result["writes"] == result["llm_requests"] == batch.repository.writes == 0
    assert batch.called == []


@pytest.mark.asyncio
async def test_exact_limit_current_model_and_replay_without_extra_work():
    batch = runner()
    result = await batch.run(limit=2, batch_size=100, **EXECUTE)
    assert batch.called == [(6, False), (4, False)]
    assert result["processed_news"] == 2
    replay = await batch.run(limit=2, batch_size=100, **EXECUTE)
    assert replay["replayed"] and len(batch.called) == 2


@pytest.mark.asyncio
async def test_force_rerun_uses_cursor_and_does_not_skip_existing_model():
    batch = runner()
    result = await batch.run(mode="force_rerun", limit=3, batch_size=1, **EXECUTE)
    assert batch.called == [(6, True), (5, True), (4, True)]
    assert result["processed_news"] == 3


@pytest.mark.asyncio
async def test_failures_advance_cursor_instead_of_reselecting_first_page():
    batch = runner()
    async def fail(news_id, force_restart=False):
        batch.called.append(news_id)
        return {"news_id": news_id, "status": "failed"}
    batch._process_single_news = fail
    result = await batch.run(limit=5, batch_size=1, min_attempts=10, **EXECUTE)
    assert batch.called == [6, 4, 3, 2, 1]
    assert result["failed_news"] == 5


@pytest.mark.asyncio
async def test_failure_rate_stops_between_items():
    batch = runner()
    async def process(news_id, force_restart=False):
        batch.called.append(news_id)
        return {"news_id": news_id, "status": "failed" if news_id == 6 else "success"}
    batch._process_single_news = process
    result = await batch.run(limit=6, max_failure_rate=.5, min_attempts=2, **EXECUTE)
    assert batch.called == [6, 4]
    assert result["stop_reason"] == "failure_rate"


@pytest.mark.asyncio
async def test_manual_stop_file_stops_before_first_call(tmp_path):
    stop = tmp_path / "STOP"
    stop.touch()
    batch = runner()
    result = await batch.run(stop_file=str(stop), **EXECUTE)
    assert result["stop_reason"] == "manual_stop" and not batch.called


@pytest.mark.asyncio
async def test_stop_and_restart_continue_from_durable_cursor():
    ledger, news = MemoryLedger(), MemoryNews()
    first = runner(ledger, news)
    original = first._process_single_news
    async def stop_after_one(news_id, force_restart=False):
        result = await original(news_id, force_restart)
        first.request_stop()
        return result
    first._process_single_news = stop_after_one
    partial = await first.run(limit=3, **EXECUTE)
    assert partial["processed_news"] == 1 and partial["stop_reason"] == "manual_stop"
    second = runner(ledger, news)
    result = await second.run(limit=3, resume=True, **EXECUTE)
    assert result["processed_news"] == 3 and second.called == [(4, False), (3, False)]


@pytest.mark.asyncio
async def test_interrupted_unknown_call_is_not_automatically_repeated():
    ledger, news = MemoryLedger(), MemoryNews()
    first = runner(ledger, news)
    async def interrupted(news_id, force_restart=False):
        raise asyncio.CancelledError()
    first._process_single_news = interrupted
    result = await first.run(limit=3, **EXECUTE)
    assert result["inflight"]["news_id"] == 6
    second = runner(ledger, news)
    result = await second.run(limit=3, resume=True, **EXECUTE)
    assert not second.called and result["failed_news"] == 1
    assert ledger.events[-1]["reason"] == "uncertain_interrupted_call_not_repeated"


@pytest.mark.asyncio
async def test_cost_reservations_prevent_second_network_request():
    batch = runner()
    async def calls(news_id, force_restart=False):
        guard = current_budget.get()
        try:
            for _ in range(3):
                guard.before_request({"model": "deepseek-v4.1-flash-1017", "max_tokens": 2000, "messages": []})
        except BatchStopped:
            return {"news_id": news_id, "status": "failed"}
        return {"news_id": news_id, "status": "success"}
    batch._process_single_news = calls
    options = {**EXECUTE, "max_cost_cny": "0.004"}
    result = await batch.run(**options)
    assert result["requests"] == 1 and result["stop_reason"] == "cost_limit"
    assert Decimal(result["reserved_cost_cny"]) <= Decimal("0.004")


@pytest.mark.asyncio
async def test_batch_and_item_lock_contention_do_not_advance_cursor():
    batch = runner()
    batch.repository.locks.add("batch:unit-batch")
    assert (await batch.run(**EXECUTE))["accepted"] is False
    batch.repository.locks.clear()
    batch.repository.locks.add("news:deepseek:6")
    result = await batch.run(**EXECUTE)
    assert result["stop_reason"] == "item_busy" and result["cursor"] is None


@pytest.mark.asyncio
async def test_execution_requires_explicit_price_and_cap():
    with pytest.raises(ValueError):
        await runner().run(dry_run=False, idempotency_key="x", max_cost_cny="1")


@pytest.mark.asyncio
async def test_network_retries_each_reserve_budget_and_disable_sdk_retries(monkeypatch):
    from backend.common.llm_call import llm_completion_with_retry

    monkeypatch.setattr(llm_completion_with_retry.retry, "wait", wait_none())
    attempts = []
    monkeypatch.setattr('backend.common.llm_call.log_llm_usage', lambda **item: attempts.append(item))
    calls = []
    def reserve(cost):
        if len(calls) >= 2:
            raise BatchStopped("budget reached")
        calls.append(cost)
    guard = RequestBudget("test-provider", "1", "1", reserve, lambda _: None)
    client = MagicMock()
    client.with_options.return_value = client
    client.chat.completions.create = AsyncMock(side_effect=openai.APIConnectionError(request=httpx.Request("POST", "https://unit.invalid")))
    with request_budget(guard), pytest.raises(BatchStopped):
        await llm_completion_with_retry(client, model="test-provider", messages=[], max_tokens=2000)
    assert client.chat.completions.create.await_count == 2
    assert len(attempts) == 2 and all(not item['success'] for item in attempts)
    assert client.with_options.call_args_list[0].kwargs == {"max_retries": 0}


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.asyncio
async def test_sync_and_nonretry_async_requests_share_the_budget_guard(monkeypatch, asynchronous):
    from backend.common import llm_call

    response = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=1, completion_tokens=1),
        choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))])
    client = MagicMock()
    client.with_options.return_value = client
    client.chat.completions.create = AsyncMock(return_value=response) if asynchronous else MagicMock(return_value=response)
    logged = []
    monkeypatch.setattr(llm_call, "log_llm_usage", lambda **row: logged.append(row))
    reservations, usage = [], []
    guard = RequestBudget("p", "1", "1", reservations.append, usage.append)
    kwargs = dict(messages=[], model="unit", provider_model="p", call_source="unit", max_tokens=20, client=client)
    with request_budget(guard):
        value = await llm_call.llm_chat_async(**kwargs) if asynchronous else llm_call.llm_chat(**kwargs)
    assert value == "ok" and len(reservations) == len(usage) == 1
    assert usage[0]["prompt_tokens"] == usage[0]["completion_tokens"] == 1
    client.with_options.assert_called_once_with(max_retries=0)
    assert len(logged) == 1 and logged[0]["response"] is response
    assert logged[0]["success"] and logged[0]["model_name"] == "unit"


def test_guard_rejects_missing_output_cap_and_unexpected_model():
    guard = RequestBudget("p", "1", "1", lambda _: None, lambda _: None)
    for params in [{"model": "p"}, {"model": "other", "max_tokens": 20}]:
        with pytest.raises(BatchStopped):
            guard.before_request(params)


def test_mutation_guard_rejects_production_before_locks_or_updates():
    from backend.repositories.analysis_batch_repository import AnalysisBatchRepository

    cursor = MagicMock()
    cursor.__enter__.return_value = cursor
    cursor.fetchone.return_value = {"db": "Sentiment_analysis"}
    conn = MagicMock()
    conn.cursor.return_value = cursor
    repo = AnalysisBatchRepository()
    context = MagicMock()
    context.__enter__.return_value = conn
    repo._connection = lambda: context
    with pytest.raises(ValueError), repo.locked("batch:p"):
        pass
    with pytest.raises(ValueError):
        repo.request_stop("p")
    with pytest.raises(ValueError):
        repo.recover(503, dry_run=False)
    assert all(call.args == ("SELECT DATABASE() AS db",) for call in cursor.execute.call_args_list)


@pytest.mark.asyncio
async def test_resume_reconciles_committed_result_after_missing_checkpoint():
    ledger, news = MemoryLedger(), MemoryNews()
    first = runner(ledger, news)
    async def committed_then_cancelled(news_id, force_restart=False):
        news.models.add((news_id, "deepseek"))
        raise asyncio.CancelledError()
    first._process_single_news = committed_then_cancelled
    await first.run(limit=1, **EXECUTE)
    second = runner(ledger, news)
    result = await second.run(limit=1, resume=True, **EXECUTE)
    assert result["success_news"] == 1 and not second.called
    assert ledger.events[-1]["reason"] == "reconciled_saved_result"


def test_vendor_usage_above_reserved_bound_is_not_silently_accepted():
    recorded = []
    guard = RequestBudget("p", "1", "1", lambda _: None, recorded.append)
    guard.before_request({"model": "p", "messages": [], "max_tokens": 20})
    with pytest.raises(BatchStopped):
        guard.after_request(SimpleNamespace(usage=SimpleNamespace(prompt_tokens=1000000, completion_tokens=0)))
    assert recorded[0]["bound_exceeded"]


@pytest.mark.asyncio
async def test_pipeline_defaults_to_p2_submission_and_ignores_legacy_limits(monkeypatch):
    from unittest.mock import Mock

    from starlette.requests import Request

    from backend.routers.pipeline import AnalysisTriggerRequest, trigger_hourly_pipeline

    run = Mock(return_value={"status": "submitted", "queued_count": 101})
    monkeypatch.setattr("backend.event_analysis.service.submit_news_analysis_pipeline", run)
    request = Request({"type": "http", "headers": []})
    request.state.username = "internal-service"
    result = await trigger_hourly_pipeline(AnalysisTriggerRequest(idempotency_key="spider"), request)
    assert result["queued_count"] == 101
    assert run.call_args.kwargs["dry_run"] is False
    assert run.call_args.kwargs["owner_username"] == "internal-service"
    assert "limit" not in run.call_args.kwargs
    assert "max_cost_cny" not in run.call_args.kwargs
    assert run.call_args.kwargs["batch_size"] == 20


@pytest.mark.asyncio
async def test_pipeline_rejects_implicit_vector_work_and_invalid_mode(monkeypatch):
    from unittest.mock import Mock

    from fastapi import HTTPException
    from starlette.requests import Request

    from backend.routers.pipeline import AnalysisTriggerRequest, trigger_hourly_pipeline

    run = Mock(side_effect=ValueError("mode 无效"))
    monkeypatch.setattr("backend.event_analysis.service.submit_news_analysis_pipeline", run)
    request = Request({"type": "http", "headers": []})
    with pytest.raises(HTTPException) as error:
        await trigger_hourly_pipeline(
            AnalysisTriggerRequest(idempotency_key="p", run_vector_index=True), request,
        )
    assert error.value.status_code == 422 and run.call_count == 0
    with pytest.raises(HTTPException) as error:
        await trigger_hourly_pipeline(AnalysisTriggerRequest(idempotency_key="p", mode="bad"), request)
    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_successful_retry_records_each_attempt_once(monkeypatch):
    from backend.common import llm_call

    logged = []
    reservations, usage = [], []
    guard = RequestBudget("provider", "1", "1", reservations.append, usage.append)
    monkeypatch.setattr(llm_call.llm_completion_with_retry.retry, "wait", wait_none())
    monkeypatch.setattr(llm_call, "log_llm_usage", lambda **row: logged.append(row))
    response = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=5, completion_tokens=3),
        choices=[SimpleNamespace(message=SimpleNamespace(content="结果"))],
    )
    error = openai.APIConnectionError(request=httpx.Request("POST", "https://unit.invalid"))
    client = MagicMock()
    client.with_options.return_value = client
    client.chat.completions.create = AsyncMock(side_effect=[error, response])
    with request_budget(guard):
        text = await llm_call.llm_chat_async(
            [],
            model="unit",
            provider_model="provider",
            call_source="analysis",
            client=client,
            retry=True,
            max_tokens=20,
        )
    assert text == "结果"
    assert [row["success"] for row in logged] == [False, True]
    assert logged[0]["error"] is error and logged[1]["response"] is response
    assert logged[1]["call_source"] == "analysis"
    assert len(reservations) == 2 and len(usage) == 1
    assert client.chat.completions.create.await_count == 2
    for call in client.chat.completions.create.await_args_list:
        assert set(call.kwargs) == {"model", "messages", "temperature", "timeout", "max_tokens"}


@pytest.mark.asyncio
async def test_usage_check_failure_keeps_success_log_without_retry(monkeypatch):
    from backend.common import llm_call

    captured = []
    monkeypatch.setattr(llm_call, "log_llm_usage", lambda **row: captured.append(row))
    client = MagicMock()
    client.with_options.return_value = client
    client.chat.completions.create = AsyncMock(return_value=SimpleNamespace(usage=None))
    guard = RequestBudget("p", "1", "1", lambda _: None, lambda _: None, strict_usage=True)
    with request_budget(guard), pytest.raises(BatchStopped, match="用量未知"):
        await llm_call.llm_completion_with_retry(client, model="p", messages=[], max_tokens=20)
    client.chat.completions.create.assert_awaited_once()
    assert [row["success"] for row in captured] == [True]


@pytest.mark.asyncio
async def test_scoring_error_does_not_discard_committed_analysis(monkeypatch):
    from backend.analysis import analyzer_runner

    runner = NewsAnalyzerRunner("unit")
    runner.db_ops = MagicMock()
    runner.db_ops.get_analysis_exists.return_value = False
    runner.result_processor = MagicMock()
    runner.result_processor.validate_analysis_result.return_value = True
    save = MagicMock()
    monkeypatch.setattr(analyzer_runner, "save_news_analysis", save)
    monkeypatch.setattr(analyzer_runner, "analyze_bond_yield_async", AsyncMock(return_value={}))
    monkeypatch.setattr(analyzer_runner, "score_news_ids", MagicMock(side_effect=ValueError("评分失败")))
    result = await runner._process_single_news(15)
    assert result["status"] == "success"
    save.assert_called_once_with(15, "unit", {}, runner.result_processor)


@pytest.mark.asyncio
async def test_analyzer_runner_rejects_model_or_validation_errors_without_writing(monkeypatch):
    from backend.analysis import analyzer_runner

    runner = NewsAnalyzerRunner("unit")
    runner.db_ops = MagicMock()
    runner.db_ops.get_analysis_exists.return_value = False
    runner.result_processor = MagicMock()
    runner.result_processor.validate_analysis_result.return_value = False
    save = MagicMock()
    monkeypatch.setattr(analyzer_runner, "save_news_analysis", save)
    analyze = AsyncMock(side_effect=[analyzer_runner.AnalysisError("调用失败"), {}])
    monkeypatch.setattr(analyzer_runner, "analyze_bond_yield_async", analyze)
    for news_id, kind in [(1, "AnalysisError"), (2, "ValueError")]:
        result = await runner._process_single_news(news_id)
        assert result["news_id"] == news_id and result["status"] == "failed"
        assert result["error_type"] == kind
    save.assert_not_called()
