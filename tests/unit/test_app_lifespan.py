"""验证应用启动、可选服务降级和退出时的资源释放顺序。"""

import asyncio
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi import FastAPI

from backend import app as application
from backend.task_execution import dispatcher


@pytest.fixture
def services(monkeypatch):
    events = []
    queue = Mock()
    queue.start = AsyncMock(side_effect=lambda: events.append("start"))
    queue.stop = AsyncMock(side_effect=lambda: events.append("stop"))
    monkeypatch.setattr(dispatcher, "AITaskDispatcher", lambda: queue)
    monkeypatch.setattr(dispatcher, "_default_dispatcher", None)
    monkeypatch.setattr(application, "init_database", lambda config: events.append("open"))
    monkeypatch.setattr(application, "close_database", lambda: events.append("close"))
    monkeypatch.setattr(application, "get_faiss_store", Mock(return_value=Mock(size=lambda: 0)))
    for name in (
        "ProjectManagementRepository",
        "UserMemoryRepository",
        "AiStrategyHistoryRepository",
        "FeishuConnectionRepository",
    ):
        monkeypatch.setattr(application, name, Mock())
    project = application.ProjectManagementRepository.from_environment.return_value
    project.mark_streaming_messages_interrupted.return_value = 1
    history = application.AiStrategyHistoryRepository.from_environment.return_value
    history.ensure_progress_schema.side_effect = lambda: events.append("workbench")
    return queue, events


async def test_app_lifespan_stops_tasks_before_closing_pools(services):
    queue, events = services
    app = FastAPI()
    async with application.app.router.lifespan_context(app):
        assert app.state.repository is application.ProjectManagementRepository.from_environment()
        app.state.repository.mark_streaming_messages_interrupted.assert_called_once_with()
        assert events == ["open", "workbench", "start"]
        dispatcher.wake_dispatcher()
        queue.wake.assert_called_once_with()
    assert events == ["open", "workbench", "start", "stop", "close"]
    dispatcher.wake_dispatcher()
    queue.wake.assert_called_once_with()


async def test_optional_index_and_queue_failures_do_not_block_workbench(services):
    queue, events = services
    application.get_faiss_store.side_effect = OSError("索引文件不完整")
    queue.start.side_effect = RuntimeError("队列不可用")
    async with application.lifespan(FastAPI()):
        assert events == ["open", "workbench", "stop"]
        dispatcher.wake_dispatcher()
        queue.wake.assert_not_called()
    assert events == ["open", "workbench", "stop", "close"]


async def test_workbench_failure_releases_pools_without_starting_tasks(services):
    queue, events = services
    history = application.AiStrategyHistoryRepository.from_environment.return_value
    history.ensure_progress_schema.side_effect = RuntimeError("缺少策略表")
    with pytest.raises(RuntimeError, match="缺少策略表"):
        async with application.lifespan(FastAPI()):
            pytest.fail("工作台未初始化，不应接收请求")
    assert events == ["open", "close"]
    queue.start.assert_not_called()


async def test_cancelling_startup_releases_queue_and_pools(services):
    queue, events = services
    queue.start.side_effect = asyncio.CancelledError
    with pytest.raises(asyncio.CancelledError):
        async with application.lifespan(FastAPI()):
            pytest.fail("启动已取消")
    assert events == ["open", "workbench", "stop", "close"]
