"""工作台研究卡 API：保存对话研究结论并同步归档至文件库。"""

from __future__ import annotations

from typing import Any, Optional

import pymysql
from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field, field_validator

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.repositories.research_card_repository import ResearchCardRepository
from backend.routers.workbench_helpers import collapse_whitespace_required, raise_repository_error

router = APIRouter(prefix=f"{API_PREFIX}/workbench/research-cards", tags=["workbench-research-cards"])


def _repository() -> ResearchCardRepository:
    return ResearchCardRepository.from_environment()


class ResearchCardCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    conclusion_markdown: str = Field(min_length=1, max_length=50000)
    asset_key: Optional[str] = Field(default=None, max_length=64)
    asset_label: Optional[str] = Field(default=None, max_length=80)
    date_range: Optional[str] = Field(default=None, max_length=80)
    conversation_id: Optional[str] = Field(default=None, max_length=36)
    message_id: Optional[str] = Field(default=None, max_length=36)
    citations: list[dict[str, Any]] = Field(default_factory=list, max_length=50)
    charts: list[dict[str, Any]] = Field(default_factory=list, max_length=5)

    @field_validator("title")
    @classmethod
    def validate_title(cls, value: str) -> str:
        return collapse_whitespace_required(value)


def _handle_card_error(exc: Exception) -> None:
    if isinstance(exc, pymysql.err.ProgrammingError) and exc.args and exc.args[0] == 1146:
        raise HTTPException(
            status_code=503,
            detail="研究卡表尚未迁移，请先执行 sql/034_chat_artifacts_and_research_cards.sql",
        ) from exc
    raise_repository_error(exc)


@router.post("", status_code=201)
def create_research_card(request: Request, body: ResearchCardCreateRequest):
    try:
        card = _repository().create_card(
            request.state.username,
            title=body.title,
            conclusion_markdown=body.conclusion_markdown,
            asset_key=body.asset_key,
            asset_label=body.asset_label,
            date_range=body.date_range,
            conversation_id=body.conversation_id,
            message_id=body.message_id,
            citations=body.citations,
            charts=body.charts,
        )
        return ok(card)
    except Exception as exc:
        _handle_card_error(exc)


@router.get("")
def list_research_cards(request: Request, limit: int = Query(50, ge=1, le=200)):
    try:
        items = _repository().list_cards(request.state.username, limit=limit)
        return ok({"items": items, "total": len(items)})
    except Exception as exc:
        _handle_card_error(exc)


@router.get("/{card_id}")
def get_research_card(request: Request, card_id: str):
    try:
        return ok(_repository().get_card(request.state.username, card_id))
    except Exception as exc:
        _handle_card_error(exc)


@router.delete("/{card_id}")
def delete_research_card(request: Request, card_id: str):
    try:
        return ok(_repository().delete_card(request.state.username, card_id))
    except Exception as exc:
        _handle_card_error(exc)
