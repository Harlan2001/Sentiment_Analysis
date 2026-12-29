"""Raw news -> real HTTP entry -> dispatcher/leases -> P2/P3/synthesis/score/read APIs."""

import asyncio
import json
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from openai import OpenAI

from backend.auth import dependencies as auth
from backend.common import llm_call
from backend.repositories.news_research_repository import NewsResearchRepository
from backend.routers import discover, news, pipeline, returns, workbench_computer
from backend.task_execution import dispatcher as dispatch
from backend.task_execution.queue import SPECS, AITaskQueue
from scripts.mock_llm_server import app as mock_app
from tests.integration.news_pipeline_helpers import cleanup_news_case, insert_news_case

pytestmark = pytest.mark.integration


class OwnedQueue(AITaskQueue):
    """Only select this test's rows; actual claim, lease, heartbeat and final writes are unchanged."""

    def __init__(self, prefix):
        super().__init__()
        self.prefix = prefix

    def owned(self, queued_only=False):
        result = {}
        with self._connection() as conn, conn.cursor() as cur:
            for kind in ("event_analysis", "factor_analysis", "event_synthesis"):
                cur.execute(f"""SELECT t.id FROM {SPECS[kind].table} t JOIN news n ON n.id=t.news_id
                    WHERE n.title=%s AND n.source='t08-contract-fixture'"""
                    + (" AND t.status='queued'" if queued_only else ""), (self.prefix,))
                result[kind] = [r["id"] for r in cur.fetchall()]
        return result

    def list_queued(self, **kwargs):
        return [(kind, str(n)) for kind, ids in self.owned(True).items() for n in ids]

    def recover_interrupted(self, **kwargs):
        return super().recover_interrupted(only=self.owned())


@pytest.fixture
async def whole_pipeline(mysql_conn, test_db_name, monkeypatch):
    assert test_db_name.endswith("_test")
    f = SimpleNamespace(**insert_news_case(mysql_conn), conn=mysql_conn, requests=[],
                        no_direction=False, fail_extraction=False)
    local_provider = TestClient(mock_app)
    local_provider.__enter__()

    def transport(request):
        assert request.url.host == "stage5.invalid"  # This transport has no network fallback.
        payload = json.loads(request.content)
        f.requests.append(payload)
        if f.fail_extraction and "一次在事件级提取" in payload["messages"][0]["content"]:
            return httpx.Response(503, json={"error": {"message": "explicit stage5 failure"}})
        response = local_provider.post("/v1/chat/completions", json=payload)
        result = response.json()
        value = json.loads(result["choices"][0]["message"]["content"])
        if f.no_direction and "impacts" in value:
            for impact in value["impacts"]:
                impact.update(analysis_state="no_significant_impact", target_direction="flat", market_effect="neutral")
            result["choices"][0]["message"]["content"] = json.dumps(value)
        return httpx.Response(response.status_code, json=result)

    provider = OpenAI(api_key="ci-dummy", base_url="http://stage5.invalid/v1",
                      http_client=httpx.Client(transport=httpx.MockTransport(transport)))
    monkeypatch.setattr(llm_call, "_sync_client", provider)
    monkeypatch.setattr(auth, "AUTH_ENABLED", True)
    monkeypatch.setattr(auth, "INTERNAL_TOKEN", "stage5-fixture-token")
    api = FastAPI()
    api.middleware("http")(auth.auth_middleware)
    for router in (pipeline.router, news.router, discover.router, returns.router, workbench_computer.router):
        api.include_router(router)
    worker = dispatch.AITaskDispatcher(queue=OwnedQueue(f.prefix), max_workers=3, domain_max_workers=1,
                                      poll_seconds=1, lease_seconds=60, heartbeat_seconds=10)
    monkeypatch.setattr(dispatch, "_default_dispatcher", worker)
    await worker.start()
    try:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=api), base_url="http://api.invalid",
                                     headers={"Authorization": "Bearer stage5-fixture-token"}) as client:
            f.client = client
            f.worker = worker
            yield f
    finally:
        await f.worker.stop()
        provider.close()
        local_provider.__exit__(None, None, None)
        cleanup_news_case(mysql_conn, f.prefix)


async def await_score(f):
    return await await_status(f, "score_status", "completed")


async def await_status(f, key, value):
    async with asyncio.timeout(90):
        while True:
            items = await asyncio.to_thread(NewsResearchRepository().project_news_many, [f.news_id])
            item = items[f.news_id]
            status = item["factor_analysis"]["status"] if key == "factor_status" else item[key]
            if status == value:
                return item
            await asyncio.sleep(0.1)


async def test_raw_news_completes_automatically_and_every_read_uses_current_result(whole_pipeline):
    f = whole_pipeline
    body = {"idempotency_key": f.prefix, "mode": "model_missing", "news_ids": [f.news_id]}
    unauth = await f.client.post("/sapi/internal/pipeline/trigger", json=body, headers={"Authorization": ""})
    assert unauth.status_code == 401
    preview = await f.client.post("/sapi/internal/pipeline/trigger", json={**body, "dry_run": True})
    assert preview.status_code == 200 and not f.requests
    response = await f.client.post("/sapi/internal/pipeline/trigger", json=body)
    assert response.status_code == 200 and response.json()["queued_count"] == 1
    current = await await_score(f)
    assert len(f.requests) == 8  # normalize + four assets + extract + review + synthesize
    assert len(current["asset_impacts"]) == len(current["research_factors"]) == 7
    assert current["score_version"] == "multi_asset_v2"
    detail = (await f.client.get(f"/sapi/news/{f.news_id}")).json()["data"]
    assert detail["importance_score"] == current["importance_score"]
    assert len(detail["research_factors"]) == 7 and detail["content_blocks"][0]["image_alt"] == "模拟图表"
    calendar = (await f.client.get("/sapi/returns/calendar", params={
        "start": f.published[:10], "end": f.published[:10],
    })).json()["data"]
    calendar_news = next(n for n in calendar["news_by_date"][f.published[:10]] if n["id"] == f.news_id)
    assert calendar_news["importance_score"] == current["importance_score"]
    assert calendar_news["direction"] == "利多" and len(calendar_news["factors"]) == 1
    replay = await f.client.post("/sapi/internal/pipeline/trigger", json=body)
    assert replay.json()["replayed"] and len(f.requests) == 8
    tasks = (await f.client.get("/sapi/workbench/computer/tasks")).json()["data"]
    own = [t for t in tasks["items"] if str(t.get("domain_id")) in {
        str(n) for ids in f.worker.queue.owned().values() for n in ids}]
    assert {t["task_type"] for t in own} >= {"event_analysis", "factor_analysis", "event_synthesis"}
    with f.conn.cursor() as q:
        for table in ("analysis", "news_factor"):
            q.execute(f"SELECT COUNT(*) FROM {table} WHERE news_id=%s", (f.news_id,))
            assert q.fetchone()[0] == 0


async def test_score_backfill_and_qualification_revocation_do_not_rerun_models(whole_pipeline):
    f = whole_pipeline
    body = {"idempotency_key": f.prefix, "mode": "model_missing", "news_ids": [f.news_id]}
    assert (await f.client.post("/sapi/internal/pipeline/trigger", json=body)).status_code == 200
    original = await await_score(f)
    calls = len(f.requests)
    with f.conn.cursor() as q:
        q.execute("DELETE FROM news_importance_score WHERE news_id=%s", (f.news_id,))
    f.conn.commit()
    response = await f.client.post("/sapi/internal/pipeline/trigger", json={**body, "idempotency_key": f.prefix + "-backfill"})
    assert response.json()["score_written"] == 1 and len(f.requests) == calls
    with f.conn.cursor() as q:
        q.execute("UPDATE research_factor_application SET research_eligible=0 WHERE factor_id IN "
                  "(SELECT factor_id FROM research_factor_event WHERE event_id=%s)",
                  (original["public_event"]["id"],))
    f.conn.commit()
    detail = (await f.client.get(f"/sapi/news/{f.news_id}")).json()["data"]
    assert detail["score_status"] == "outdated" and detail["importance_score"] is None
    assert len(f.requests) == calls


async def test_no_direction_completes_without_factor_or_synthesis_model_calls(whole_pipeline):
    f = whole_pipeline
    f.no_direction = True
    response = await f.client.post("/sapi/internal/pipeline/trigger", json={
        "idempotency_key": f.prefix, "mode": "model_missing", "news_ids": [f.news_id],
    })
    assert response.status_code == 200
    item = await await_score(f)
    assert len(f.requests) == 5 and not item["research_factors"]
    assert all(i["market_effect"] == "neutral" for i in item["asset_impacts"])
    assert item["multi_asset_synthesis"] is not None


async def test_failed_p3_retries_only_failed_stage_via_existing_task_api(whole_pipeline):
    f = whole_pipeline
    f.fail_extraction = True
    await f.client.post("/sapi/internal/pipeline/trigger", json={
        "idempotency_key": f.prefix, "mode": "model_missing", "news_ids": [f.news_id],
    })
    failed = await await_status(f, "factor_status", "failed")
    p2 = [r for r in f.requests if '输出 {"impacts": [...]}' in r["messages"][1]["content"]]
    f.fail_extraction = False
    retry = await f.client.post(f'/sapi/workbench/computer/tasks/factor_analysis/{failed["factor_analysis"]["id"]}/retry')
    assert retry.status_code == 202
    assert (await await_score(f))["score_status"] == "completed"
    assert len(p2) == 4
    assert len([r for r in f.requests if '输出 {"impacts": [...]}' in r["messages"][1]["content"]]) == 4


async def test_queued_work_survives_a_dispatcher_restart(whole_pipeline, monkeypatch):
    f = whole_pipeline
    await f.worker.stop()
    response = await f.client.post("/sapi/internal/pipeline/trigger", json={
        "idempotency_key": f.prefix, "mode": "model_missing", "news_ids": [f.news_id],
    })
    assert response.json()["queued_count"] == 1 and not f.requests
    f.worker = dispatch.AITaskDispatcher(queue=OwnedQueue(f.prefix), max_workers=3, domain_max_workers=1,
                                        poll_seconds=1, lease_seconds=60, heartbeat_seconds=10)
    monkeypatch.setattr(dispatch, "_default_dispatcher", f.worker)
    await f.worker.start()
    assert (await await_score(f))["score_status"] == "completed"


async def test_score_write_failure_preserves_synthesis_and_backfills_without_model(whole_pipeline, monkeypatch):
    from backend.repositories.news_importance_repository import NewsImportanceRepository

    f = whole_pipeline
    original = NewsImportanceRepository.upsert_many

    def fail(*args, **kwargs):
        raise RuntimeError("explicit stage5 score write failure")

    monkeypatch.setattr(NewsImportanceRepository, "upsert_many", fail)
    body = {"idempotency_key": f.prefix, "mode": "model_missing", "news_ids": [f.news_id]}
    await f.client.post("/sapi/internal/pipeline/trigger", json=body)
    failed = await await_status(f, "score_status", "failed")
    assert failed["synthesis_analysis"]["status"] == "completed"
    count = len(f.requests)
    monkeypatch.setattr(NewsImportanceRepository, "upsert_many", original)
    result = await f.client.post("/sapi/internal/pipeline/trigger", json={**body, "idempotency_key": f.prefix + "-retry"})
    assert result.json()["score_written"] == 1 and len(f.requests) == count
