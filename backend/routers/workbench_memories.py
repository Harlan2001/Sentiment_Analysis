"""管理当前用户的个人记忆及会话中的记忆使用偏好。"""

from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Query, Request
from pydantic import AfterValidator, BaseModel, Field

from backend.config.config import API_PREFIX
from backend.repositories.user_memory_repository import UserMemoryRepository
from backend.routers.workbench_helpers import (
    UpdateRequest,
    WorkbenchTitle,
    repository_errors,
    strip_to_required,
)

router = APIRouter(prefix=f"{API_PREFIX}/workbench/memories", tags=["workbench-memories"])
settings_router = APIRouter(prefix=f"{API_PREFIX}/workbench/memory-settings", tags=["workbench-memories"])

MemoryCategory = Literal[
    "response_preference",
    "user_background",
    "long_term_interest",
    "personal_constraint",
]
MemoryStatus = Literal["pending", "active", "disabled"]


UserMemoryContent = Annotated[
    str, Field(min_length=1, max_length=2000), AfterValidator(strip_to_required)
]


class MemoryCreateRequest(BaseModel):
    category: MemoryCategory = "response_preference"
    title: WorkbenchTitle
    content: UserMemoryContent
    is_pinned: bool = False


class MemoryUpdateRequest(UpdateRequest):
    category: Optional[MemoryCategory] = None
    title: WorkbenchTitle | None = None
    content: UserMemoryContent | None = None
    status: Optional[MemoryStatus] = None
    is_pinned: Optional[bool] = None


class MemorySettingsUpdateRequest(UpdateRequest):
    memory_enabled: Optional[bool] = None
    auto_extract_enabled: Optional[bool] = None


@router.get("")
def list_memories(
    request: Request,
    status: Optional[MemoryStatus] = None,
    category: Optional[MemoryCategory] = None,
    query: Optional[str] = Query(default=None, max_length=100),
    limit: int = Query(default=100, ge=1, le=100),
):
    repository: UserMemoryRepository = request.app.state.user_memory_repository
    with repository_errors():
        return {"data": repository.list_user_memories(request.state.username, status, category, query, limit)}


@router.post("", status_code=201)
def create_memory(request: Request, body: MemoryCreateRequest):
    repository: UserMemoryRepository = request.app.state.user_memory_repository
    with repository_errors():
        return {
            "data": repository.create_user_memory(
                request.state.username,
                body.category,
                body.title,
                body.content,
                is_pinned=body.is_pinned,
            )
        }


@router.patch("/{memory_id}")
def update_memory(request: Request, memory_id: str, body: MemoryUpdateRequest):
    repository: UserMemoryRepository = request.app.state.user_memory_repository
    with repository_errors():
        return {
            "data": repository.update_user_memory(
                request.state.username,
                memory_id,
                body.model_dump(exclude_unset=True),
            )
        }


@router.delete("/{memory_id}")
def delete_memory(request: Request, memory_id: str):
    repository: UserMemoryRepository = request.app.state.user_memory_repository
    with repository_errors():
        return {"data": repository.delete_user_memory(request.state.username, memory_id)}


@router.delete("")
def clear_memories(request: Request):
    repository: UserMemoryRepository = request.app.state.user_memory_repository
    with repository_errors():
        return {"data": repository.clear_user_memories(request.state.username)}


@settings_router.get("")
def get_memory_settings(request: Request):
    repository: UserMemoryRepository = request.app.state.user_memory_repository
    with repository_errors():
        return {"data": repository.get_user_memory_settings(request.state.username)}


@settings_router.patch("")
def update_memory_settings(request: Request, body: MemorySettingsUpdateRequest):
    repository: UserMemoryRepository = request.app.state.user_memory_repository
    with repository_errors():
        return {
            "data": repository.update_user_memory_settings(
                request.state.username,
                body.model_dump(exclude_unset=True),
            )
        }
