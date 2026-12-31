"""管理项目记忆和成员权限，按项目检查读写范围。"""

from typing import Literal, Optional

from fastapi import APIRouter, Request
from pydantic import BaseModel, model_validator

from backend.config.config import API_PREFIX
from backend.repositories.project_management_repository import ProjectManagementRepository
from backend.routers.workbench_helpers import (
    ProjectMemoryCategory,
    ProjectMemoryContent,
    UpdateRequest,
    WorkbenchTitle,
    collapse_whitespace_required,
    repository_errors,
)

router = APIRouter(prefix=f"{API_PREFIX}/workbench/projects", tags=["workbench-project-management"])

MemberRole = Literal["editor"]


class ProjectMemoryCreateRequest(BaseModel):
    category: ProjectMemoryCategory = "other"
    title: WorkbenchTitle
    content: ProjectMemoryContent
    is_active: bool = True


class ProjectMemoryUpdateRequest(UpdateRequest):
    category: Optional[ProjectMemoryCategory] = None
    title: WorkbenchTitle | None = None
    content: ProjectMemoryContent | None = None
    is_active: Optional[bool] = None

    @model_validator(mode="after")
    def reject_null_values(self):
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise ValueError("更新字段不能为 null")
        return self


class ProjectMemberUpsertRequest(BaseModel):
    role: MemberRole


@router.get("/{project_id}/memories")
def list_project_memories(request: Request, project_id: str, include_inactive: bool = True):
    repository: ProjectManagementRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.list_project_memories(request.state.username, project_id, include_inactive)}


@router.post("/{project_id}/memories", status_code=201)
def create_project_memory(request: Request, project_id: str, body: ProjectMemoryCreateRequest):
    repository: ProjectManagementRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.create_project_memory(request.state.username, project_id, body.category, body.title, body.content, body.is_active)}


@router.get("/{project_id}/memories/{memory_id}")
def get_project_memory(request: Request, project_id: str, memory_id: str):
    repository: ProjectManagementRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.get_project_memory(request.state.username, project_id, memory_id)}


@router.patch("/{project_id}/memories/{memory_id}")
def update_project_memory(request: Request, project_id: str, memory_id: str, body: ProjectMemoryUpdateRequest):
    repository: ProjectManagementRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.update_project_memory(request.state.username, project_id, memory_id, body.model_dump(exclude_unset=True))}


@router.delete("/{project_id}/memories/{memory_id}")
def delete_project_memory(request: Request, project_id: str, memory_id: str):
    repository: ProjectManagementRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.delete_project_memory(request.state.username, project_id, memory_id)}


@router.get("/{project_id}/members")
def list_project_members(request: Request, project_id: str):
    repository: ProjectManagementRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.list_project_members(request.state.username, project_id)}


@router.put("/{project_id}/members/{member_username}")
def upsert_project_member(request: Request, project_id: str, member_username: str, body: ProjectMemberUpsertRequest):
    repository: ProjectManagementRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.upsert_project_member(request.state.username, project_id, collapse_whitespace_required(member_username), body.role)}


@router.delete("/{project_id}/members/{member_username}")
def remove_project_member(request: Request, project_id: str, member_username: str):
    repository: ProjectManagementRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.remove_project_member(request.state.username, project_id, member_username)}
