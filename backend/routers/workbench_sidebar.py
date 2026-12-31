"""汇总工作台侧栏内容，列出回收站项目并按用户清空。"""

from fastapi import APIRouter, Query, Request

from backend.config.config import API_PREFIX
from backend.repositories.ai_strategy_history_repository import AiStrategyHistoryRepository
from backend.repositories.conversation_repository import ConversationRepository
from backend.repositories.news_summary_repository import DailyNewsSummaryRepository
from backend.repositories.report_generation_repository import ReportGenerationRepository
from backend.routers.workbench_helpers import repository_errors

router = APIRouter(prefix=f"{API_PREFIX}/workbench", tags=["workbench-sidebar"])


# 组合当前用户可见的项目和会话，供侧栏统一展示。
@router.get("/sidebar")
def get_sidebar(request: Request, conversation_limit: int = Query(default=5, ge=1, le=5)):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        data = repository.get_sidebar(request.state.username, conversation_limit)
    data["current_user"] = {
        "id": request.state.username,
        "username": request.state.username,
        "display_name": request.state.username,
        "authenticated": True,
        "role": getattr(request.state, "role", "user"),
    }
    return {"data": data}


# 汇集不同业务模块的已删除条目供回收站展示。
@router.get("/deleted-items")
def get_deleted_items(request: Request):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        username = request.state.username
        data = repository.list_deleted_items(username)
        data["deleted_strategies"] = AiStrategyHistoryRepository.from_environment().list_deleted_conversations(username)
        data["deleted_reports"] = ReportGenerationRepository.from_environment().list_deleted_tasks(username)
        data["deleted_news_summaries"] = DailyNewsSummaryRepository.from_environment().list_deleted_tasks(username)
        return {"data": data}


@router.delete("/deleted-items")
def empty_deleted_items(request: Request):
    """永久清空当前账号在各业务模块中的回收站记录。"""
    repository: ConversationRepository = request.app.state.repository
    username = request.state.username
    with repository_errors():
        counts = repository.permanently_delete_all_deleted_items(username)
        counts["strategies"] = AiStrategyHistoryRepository.from_environment().permanently_delete_all_deleted_conversations(username)
        counts["reports"] = ReportGenerationRepository.from_environment().permanently_delete_all_deleted_tasks(username)
        counts["news_summaries"] = DailyNewsSummaryRepository.from_environment().permanently_delete_all_deleted_tasks(username)
        return {"data": counts}
