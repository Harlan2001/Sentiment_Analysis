"""账号级首页布局 API。"""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator, model_validator

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.repositories.workbench_home_repository import WorkbenchHomeRepository
from backend.routers.workbench_helpers import raise_repository_error
from backend.workbench_home_service import HomeOverviewService

router = APIRouter(prefix=f"{API_PREFIX}/workbench/home", tags=["workbench-home"])

HomeCardId = Literal[
    "market_snapshot",
    "top_news",
    "research_rankings",
    "forecast_summary",
    "watchlist",
    "portfolio",
    "tasks",
]

_HEIGHT_RANGES = {
    "market_snapshot": (3, 6),
    "top_news": (4, 10),
    "research_rankings": (4, 10),
    "forecast_summary": (3, 8),
    "watchlist": (3, 8),
    "portfolio": (3, 8),
    "tasks": (3, 8),
}
_DESKTOP_WIDTH_RANGES = {
    "market_snapshot": (6, 12),
    "top_news": (4, 12),
    "research_rankings": (4, 12),
    "forecast_summary": (4, 12),
    "watchlist": (3, 12),
    "portfolio": (3, 12),
    "tasks": (3, 12),
}
_MOBILE_WIDTH_RANGES = {card_id: (2, 4) for card_id in _HEIGHT_RANGES}


class HomeLayoutModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HomeLayoutItem(HomeLayoutModel):
    id: HomeCardId
    x: StrictInt = Field(ge=0)
    y: StrictInt = Field(ge=0, le=1000)
    w: StrictInt = Field(ge=0)
    h: StrictInt = Field(ge=0)


class HomeLayoutSection(HomeLayoutModel):
    items: list[HomeLayoutItem] = Field(max_length=7)


class HomeBreakpoints(HomeLayoutModel):
    desktop: HomeLayoutSection
    mobile: HomeLayoutSection


def _overlaps(left: HomeLayoutItem, right: HomeLayoutItem) -> bool:
    return (
        left.x < right.x + right.w
        and right.x < left.x + left.w
        and left.y < right.y + right.h
        and right.y < left.y + left.h
    )


def _validate_section(section: HomeLayoutSection, breakpoint: Literal["desktop", "mobile"]) -> set[str]:
    columns = 12 if breakpoint == "desktop" else 4
    width_ranges = _DESKTOP_WIDTH_RANGES if breakpoint == "desktop" else _MOBILE_WIDTH_RANGES
    seen: set[str] = set()
    for index, item in enumerate(section.items):
        if item.id in seen:
            raise ValueError(f"{breakpoint} 中卡片 {item.id} 重复")
        seen.add(item.id)
        min_width, max_width = width_ranges[item.id]
        min_height, max_height = _HEIGHT_RANGES[item.id]
        if not min_width <= item.w <= max_width:
            raise ValueError(
                f"{breakpoint}.{item.id}.w 必须在 {min_width}..{max_width} 之间"
            )
        if not min_height <= item.h <= max_height:
            raise ValueError(
                f"{breakpoint}.{item.id}.h 必须在 {min_height}..{max_height} 之间"
            )
        if item.x + item.w > columns:
            raise ValueError(f"{breakpoint}.{item.id} 超出 {columns} 列网格")
        if item.y + item.h > 1000:
            raise ValueError(f"{breakpoint}.{item.id} 超出最大纵向范围 1000")
        for previous in section.items[:index]:
            if _overlaps(previous, item):
                raise ValueError(f"{breakpoint} 中卡片 {previous.id} 与 {item.id} 重叠")
    return seen


class HomeLayoutConfig(HomeLayoutModel):
    schema_version: Literal[1]
    layouts: HomeBreakpoints

    @field_validator("schema_version", mode="before")
    @classmethod
    def require_integer_schema_version(cls, value):
        if type(value) is not int:
            raise ValueError("schema_version 必须是整数 1")
        return value

    @model_validator(mode="after")
    def validate_layout(self):
        desktop_ids = _validate_section(self.layouts.desktop, "desktop")
        mobile_ids = _validate_section(self.layouts.mobile, "mobile")
        if desktop_ids != mobile_ids:
            raise ValueError("desktop 与 mobile 必须包含相同的卡片 ID 集合")
        if len(self.layouts.desktop.items) + len(self.layouts.mobile.items) > 14:
            raise ValueError("两个断点的布局项总数不能超过 14")
        return self


class HomeLayoutUpdateRequest(HomeLayoutModel):
    expected_revision: StrictInt = Field(ge=0)
    config: HomeLayoutConfig


def _repository() -> WorkbenchHomeRepository:
    return WorkbenchHomeRepository.from_environment()


def _overview_service() -> HomeOverviewService:
    return HomeOverviewService()


def _owner_username(request: Request) -> str:
    username = getattr(request.state, "username", None)
    role = getattr(request.state, "role", None)
    if not username or username == "anonymous" or role == "visitor":
        raise HTTPException(status_code=401, detail="首页布局需要登录账号")
    return username


@router.get("/layout")
def get_home_layout(owner_username: Annotated[str, Depends(_owner_username)]):
    try:
        layout = _repository().get(owner_username)
    except Exception as exc:
        raise_repository_error(exc)
    if layout is None:
        layout = {"config": None, "revision": 0, "updated_at": None}
    return ok(layout)


@router.get("/overview")
def get_home_overview():
    """首页公共研究读模型；访客可读，且绝不触发模型或写操作。"""

    return ok(_overview_service().overview())


@router.put("/layout")
def put_home_layout(
    body: HomeLayoutUpdateRequest,
    owner_username: Annotated[str, Depends(_owner_username)],
):
    try:
        layout = _repository().save(
            owner_username,
            expected_revision=body.expected_revision,
            config=body.config.model_dump(),
        )
    except Exception as exc:
        raise_repository_error(exc)
    return ok(layout)
