"""Single-owner asynchronous news batches, bounded by publication time and daily cost."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from datetime import datetime

from backend.analysis.news_auto_policy import AutoNewsSettings, china_now, news_window
from backend.common.llm_budget import RequestBudget, request_budget
from backend.common.request_trace import request_context
from backend.repositories.news_auto_repository import AutoNewsBusy, NewsAutoRepository

logger = logging.getLogger(__name__)


class FencedNewsOperations:
    def __init__(self, original, repository, session, item, clock):
        self.original = original
        self.repository = repository
        self.session = session
        self.item = item
        self.clock = clock

    def __getattr__(self, name):
        return getattr(self.original, name)

    def save_analysis_result(self, *args, **kwargs):
        self.repository.fence_effect(kwargs["conn"], self.session, self.item, self.clock())
        return self.original.save_analysis_result(*args, **kwargs)


class NewsAutoService:
    def __init__(self, settings: AutoNewsSettings, *, repository=None,
                 runner_factory=None, clock: Callable[[], datetime] = china_now):
        self.settings = settings
        self.repository = repository or NewsAutoRepository(settings)
        self.runner_factory = runner_factory
        self.clock = clock
        self.task: asyncio.Task | None = None
        self.stopping = False
        self.active = False
        self.last_check: datetime | None = None
        self.last_state = "已停用" if not settings.enabled else "等待处理"

    async def tick(self) -> None:
        if not self.settings.enabled or self.stopping:
            return
        self.settings.validate()
        self.last_check = self.clock()
        with self.repository.session() as session:
            self.repository.interrupt_orphans(session)
            control = self.repository.control(session.connection, self.clock())
            session.connection.commit()
            if control.get("paused"):
                self.last_state = "今日额度已用完" if control.get("reason") == "daily_budget" else "已暂停"
                return
            rows = self.repository.candidates(session, self.clock())
            self.last_state = "等待新数据" if not rows else "处理中"
            for row in rows:
                if self.stopping:
                    break
                item = self.repository.claim(session, int(row["news_id"]), self.clock())
                if item is None:
                    continue
                self.active = True
                guard = RequestBudget(
                    self.settings.provider, self.settings.input_price, self.settings.output_price,
                    lambda amount: self.repository.reserve(session, item, amount, self.clock()),
                    lambda usage: self.repository.observe(session, item, usage), strict_usage=True,
                )
                token = request_context.set(f"news-auto:{item.run_id}:{item.news_id}")
                status = "failed"
                try:
                    if self.runner_factory is None:
                        from backend.analysis.analyzer_runner import NewsAnalyzerRunner

                        runner = NewsAnalyzerRunner(model_name=self.settings.model)
                    else:
                        runner = self.runner_factory()
                    runner.db_ops = FencedNewsOperations(
                        runner.db_ops, self.repository, session, item, self.clock,
                    )
                    with request_budget(guard):
                        result = await asyncio.wait_for(
                            runner._process_single_news(item.news_id, force_restart=False),
                            timeout=self.settings.item_timeout_seconds,
                        )
                    status = result["status"]
                except asyncio.CancelledError:
                    item.stop_code = "shutdown"
                    raise
                except Exception:
                    logger.exception("自动新闻分析失败，已停止当前批次")
                finally:
                    request_context.reset(token)
                    self.active = False
                    self.repository.finish(session, item, status, self.clock())
                control = self.repository.control(session.connection, self.clock())
                session.connection.commit()
                if control.get("paused"):
                    self.last_state = "今日额度已用完" if control.get("reason") == "daily_budget" else "已暂停"
                    break
            else:
                self.last_state = "等待下一批"

    async def _loop(self) -> None:
        while not self.stopping:
            try:
                await self.tick()
            except AutoNewsBusy:
                self.last_state = "其他实例处理中"
            except asyncio.CancelledError:
                raise
            except Exception:
                self.last_state = "处理受阻"
                logger.exception("自动新闻处理受阻，未自动重试新闻或放宽目标限制")
            await asyncio.sleep(self.settings.poll_seconds)

    def start(self) -> None:
        if self.settings.enabled and self.task is None:
            self.task = asyncio.create_task(self._loop(), name="news-auto-processing")

    async def stop(self) -> None:
        self.stopping = True
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None

    async def status(self) -> dict:
        start, end = news_window(self.clock())
        result = {
            "enabled": self.settings.enabled, "state": self.last_state,
            "window_start": str(start), "window_end": str(end),
            "batch_size": self.settings.batch_size, "concurrency": 1,
            "active": self.active, "last_check": str(self.last_check) if self.last_check else None,
            "daily_budget_cny": self.settings.daily_budget, "reserved_today_cny": None,
            "missing_conditions": [], "next_step": "等待三个月范围内的新新闻或缺失分析",
        }
        if not self.settings.enabled:
            result.update(missing_conditions=["自动处理尚未启用"], next_step="完成模型、预算和目标配置后启用")
            return result
        try:
            data = await asyncio.to_thread(self.repository.snapshot, self.clock())
            result["reserved_today_cny"] = data["budget"]["reserved_cost_cny"]
            if data["control"].get("paused"):
                result.update(state="已暂停", next_step="核查停止原因后由管理员恢复；失败新闻不会自动重发")
        except Exception:
            result.update(state="处理受阻", missing_conditions=["运行条件尚未满足"],
                          next_step="请管理员核对目标、审计字段和预算配置")
        return result


async def start_news_auto(app) -> None:
    try:
        settings = AutoNewsSettings.from_environment()
    except (ValueError, RuntimeError):
        logger.exception("自动新闻处理配置无效，保持停用")
        app.state.news_auto_config_invalid = True
        settings = AutoNewsSettings(enabled=False)
    service = NewsAutoService(settings)
    app.state.news_auto_service = service
    service.start()


async def stop_news_auto(app) -> None:
    service = getattr(app.state, "news_auto_service", None)
    if service:
        await service.stop()
