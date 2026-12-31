"""组装 FastAPI 路由和中间件，管理数据库、向量检索和后台任务的启动与关闭。"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from backend.common.logging_config import setup_logging

setup_logging()
from backend.auth.dependencies import auth_middleware
from backend.common.database import DatabaseConfig, close_database, init_database
from backend.common.request_trace import RequestTraceMiddleware
from backend.common.vector_store import get_faiss_store
from backend.config.config import MYSQL_CONFIG
from backend.integrations.feishu.repository import FeishuConnectionRepository
from backend.repositories.ai_strategy_history_repository import AiStrategyHistoryRepository
from backend.repositories.project_management_repository import ProjectManagementRepository
from backend.repositories.user_memory_repository import UserMemoryRepository
from backend.routers.ai_strategy_generation import (
    router as ai_strategy_generation_router,
)
from backend.routers.auth import router as auth_router
from backend.routers.change import router as change_router
from backend.routers.credit_spread import router as credit_spread_router
from backend.routers.daily_news_summary import router as daily_news_summary_router
from backend.routers.dashboard import router as dashboard_router
from backend.routers.discover import router as discover_router
from backend.routers.factors import router as factors_router
from backend.routers.feishu_mcp import router as feishu_mcp_router
from backend.routers.file_library import router as file_library_router
from backend.routers.forecast import router as forecast_router
from backend.routers.futures import router as futures_router
from backend.routers.graph_augment import router as graph_augment_router
from backend.routers.macro import router as macro_router
from backend.routers.macro_data import router as macro_data_router
from backend.routers.market_data import router as market_data_router
from backend.routers.mcp_business import router as mcp_business_router
from backend.routers.news import router as news_router
from backend.routers.news_auto import router as news_auto_router
from backend.routers.pipeline import router as pipeline_router
from backend.routers.platform_readiness import router as platform_readiness_router
from backend.routers.policy_documents import router as policy_documents_router
from backend.routers.portfolio_research import router as portfolio_research_router
from backend.routers.portfolios import router as portfolios_router
from backend.routers.report_generation import router as report_generation_router
from backend.routers.research import router as research_router
from backend.routers.research_events import router as research_events_router
from backend.routers.research_factors import router as research_factors_router
from backend.routers.research_market import router as research_market_router
from backend.routers.returns import router as returns_router
from backend.routers.skills import router as skills_router
from backend.routers.strategy import router as strategy_router
from backend.routers.strategy_research import router as strategy_research_router
from backend.routers.treasury import router as treasury_router
from backend.routers.watchlist import router as watchlist_router
from backend.routers.workbench_computer import router as workbench_computer_router
from backend.routers.workbench_conversations import router as workbench_conversations_router
from backend.routers.workbench_home import router as workbench_home_router
from backend.routers.workbench_memories import router as workbench_memories_router
from backend.routers.workbench_memories import settings_router as workbench_memory_settings_router
from backend.routers.workbench_project_management import (
    router as workbench_project_management_router,
)
from backend.routers.workbench_projects import router as workbench_projects_router
from backend.routers.workbench_research_cards import router as workbench_research_cards_router
from backend.routers.workbench_sidebar import router as workbench_sidebar_router
from backend.routers.workbench_users import router as workbench_users_router
from backend.task_execution.dispatcher import running_dispatcher

logger = logging.getLogger(__name__)


def _init_workbench(app: FastAPI) -> None:
    """初始化工作台仓储、检查策略历史表，并标记上次退出时中断的流式消息。"""
    app.state.repository = ProjectManagementRepository.from_environment()
    app.state.user_memory_repository = UserMemoryRepository.from_environment()
    history_repository = AiStrategyHistoryRepository.from_environment()
    history_repository.ensure_recycle_bin_schema()
    history_repository.ensure_progress_schema()
    app.state.feishu_mcp_repository = FeishuConnectionRepository()
    interrupted = app.state.repository.mark_streaming_messages_interrupted()
    if interrupted:
        logger.warning("已将 %d 条未完成工作台助手消息标记为中断", interrupted)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """先初始化数据库和工作台，再接收任务。退出时先停止调度器，最后归还连接池。"""
    init_database(DatabaseConfig(**MYSQL_CONFIG))
    try:
        try:
            store = get_faiss_store()
            logger.info("本地向量索引就绪，向量数 %d", store.size())
        except (ImportError, OSError, RuntimeError, ValueError) as exc:
            logger.warning("本地向量索引不可用，其他接口继续启动: %s", exc)
        _init_workbench(app)
        async with running_dispatcher():
            yield
    finally:
        close_database()


app = FastAPI(title="Bond Yield Backend", lifespan=lifespan)
app.add_middleware(RequestTraceMiddleware)

# 认证凭据通过请求头或查询参数传递，跨域请求无需携带浏览器凭据。
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# 未处理异常日志中间件
@app.middleware("http")
async def log_unhandled_exceptions(request: Request, call_next):
    try:
        return await call_next(request)
    except Exception:
        logger.exception("未处理异常: %s %s", request.method, request.url.path)
        raise


# 认证保持在最外层。
app.middleware("http")(auth_middleware)


app.include_router(auth_router)
app.include_router(ai_strategy_generation_router)
app.include_router(macro_router)
app.include_router(factors_router)
app.include_router(news_router)
app.include_router(news_auto_router)
app.include_router(pipeline_router)
app.include_router(market_data_router)
app.include_router(platform_readiness_router)
app.include_router(policy_documents_router)
app.include_router(portfolios_router)
app.include_router(portfolio_research_router)
app.include_router(forecast_router)
app.include_router(futures_router)
app.include_router(graph_augment_router)
app.include_router(report_generation_router)
app.include_router(research_market_router)
app.include_router(research_events_router)
app.include_router(research_factors_router)
app.include_router(research_router)
app.include_router(change_router)
app.include_router(credit_spread_router)
app.include_router(dashboard_router)
app.include_router(macro_data_router)
app.include_router(mcp_business_router)
app.include_router(discover_router)
app.include_router(returns_router)
app.include_router(daily_news_summary_router)
app.include_router(workbench_sidebar_router)
app.include_router(workbench_projects_router)
app.include_router(workbench_conversations_router)
app.include_router(workbench_home_router)
app.include_router(workbench_memories_router)
app.include_router(workbench_research_cards_router)
app.include_router(workbench_memory_settings_router)
app.include_router(workbench_project_management_router)
app.include_router(workbench_computer_router)
app.include_router(watchlist_router)
app.include_router(feishu_mcp_router)
app.include_router(file_library_router)
app.include_router(skills_router)
app.include_router(strategy_router)
app.include_router(strategy_research_router)
app.include_router(treasury_router)
app.include_router(workbench_users_router)


@app.get("/health")
def health():
    return {"status": "ok"}
