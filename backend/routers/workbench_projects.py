"""管理工作台项目，创建时可同时设置初始记忆和成员。"""

from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Query, Request
from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from backend.config.config import API_PREFIX
from backend.repositories.conversation_repository import ConversationRepository
from backend.routers.workbench_helpers import (
    ProjectMemoryCategory,
    ProjectMemoryContent,
    UpdateRequest,
    WorkbenchTitle,
    collapse_whitespace_required,
    repository_errors,
)

router = APIRouter(prefix=f"{API_PREFIX}/workbench/projects", tags=["workbench-projects"])


ProjectName = Annotated[
    str, Field(min_length=1, max_length=80), AfterValidator(collapse_whitespace_required)
]
ProjectDescription = Annotated[
    str, Field(max_length=1000), AfterValidator(lambda value: value.strip() or None)
]


class InitialMemoryRequest(BaseModel):
    category: ProjectMemoryCategory = "other"
    title: WorkbenchTitle
    content: ProjectMemoryContent


class InitialMemberRequest(BaseModel):
    username: str = Field(min_length=1, max_length=191)
    role: Literal["editor"] = "editor"

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        return collapse_whitespace_required(value)


class ProjectCreateRequest(BaseModel):
    name: ProjectName
    description: ProjectDescription | None = None
    client_request_id: Optional[str] = Field(default=None, min_length=1, max_length=191)
    initial_memories: list[InitialMemoryRequest] = Field(default_factory=list, max_length=20)
    initial_members: list[InitialMemberRequest] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_initial_members(self):
        usernames = [member.username for member in self.initial_members]
        if len(usernames) != len(set(usernames)):
            raise ValueError("初始成员不能重复")
        return self


class ProjectUpdateRequest(UpdateRequest):
    name: ProjectName | None = None
    description: ProjectDescription | None = None


@router.get("")
def list_projects(request: Request, limit: int = Query(default=20, ge=1, le=50), cursor: Optional[str] = None):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.list_projects(request.state.username, limit, cursor)}


# 将初始记忆、成员和客户端请求标识随项目一次提交，便于安全重试。
@router.post("", status_code=201)
def create_project(request: Request, body: ProjectCreateRequest):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        return {
            "data": repository.create_project(
                request.state.username,
                body.name,
                body.description,
                body.client_request_id,
                [item.model_dump() for item in body.initial_memories],
                [item.model_dump() for item in body.initial_members],
            )
        }


@router.get("/{project_id}")
def get_project(request: Request, project_id: str):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.get_project(request.state.username, project_id)}


@router.patch("/{project_id}")
def update_project(request: Request, project_id: str, body: ProjectUpdateRequest):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.update_project(request.state.username, project_id, body.model_dump(exclude_unset=True))}


# 按项目权限决定可查询的会话范围，将分页游标与归档条件传给仓储。
@router.get("/{project_id}/conversations")
def list_project_conversations(
    request: Request,
    project_id: str,
    limit: int = Query(default=20, ge=1, le=50),
    cursor: Optional[str] = None,
    archived: bool = False,
    conversation_owner: Optional[str] = None,
    include_all_members: bool = False,
):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        return {
            "data": repository.list_conversations(
                request.state.username,
                project_id,
                limit,
                cursor,
                archived,
                conversation_owner,
                include_all_members,
            )
        }


@router.delete("/{project_id}")
def delete_project(request: Request, project_id: str):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.soft_delete_project(request.state.username, project_id)}


@router.post("/{project_id}/restore")
def restore_project(request: Request, project_id: str):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.restore_project(request.state.username, project_id)}


@router.delete("/{project_id}/permanently")
def permanently_delete_project(request: Request, project_id: str):
    repository: ConversationRepository = request.app.state.repository
    with repository_errors():
        return {"data": repository.permanently_delete_project(request.state.username, project_id)}
