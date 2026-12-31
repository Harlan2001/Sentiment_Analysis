"""测试路由的异常映射、输入校验、分页及模型优先级查询。"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pymysql
import pytest
from fastapi import HTTPException

from backend.common.db_analysis import AnalysisQueries
from backend.common.pagination import offset, paginated_payload, total_pages
from backend.repositories.base import RepositoryError
from backend.repositories.file_library_repository import FileLibraryRepository
from backend.repositories.workbench_repository import (
    WorkbenchConflictError,
    WorkbenchNotFoundError,
)
from backend.routers import workbench_research_cards as cards
from backend.routers.workbench_conversations import ConversationUpdateRequest, MessageCreateRequest
from backend.routers.workbench_helpers import (
    collapse_whitespace_required,
    repository_errors,
    strip_to_required,
)
from backend.routers.workbench_memories import (
    MemoryCreateRequest,
    MemorySettingsUpdateRequest,
    MemoryUpdateRequest,
)
from backend.routers.workbench_project_management import (
    ProjectMemoryCreateRequest,
    ProjectMemoryUpdateRequest,
)
from backend.routers.workbench_projects import (
    InitialMemoryRequest,
    ProjectCreateRequest,
    ProjectUpdateRequest,
)


def test_repository_error_maps_status_code():
    with pytest.raises(HTTPException) as exc_info:
        with repository_errors():
            raise WorkbenchNotFoundError("未找到")
    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "未找到"


def test_repository_error_respects_custom_status():
    class TeapotError(RepositoryError):
        status_code = 418

    with pytest.raises(HTTPException) as exc_info:
        with repository_errors():
            raise TeapotError("teapot")
    assert exc_info.value.status_code == 418


def test_keyerror_maps_to_404():
    with pytest.raises(HTTPException) as exc_info:
        with repository_errors():
            raise KeyError("missing_key")
    assert exc_info.value.status_code == 404


def test_unknown_error_reraised():
    cause = RuntimeError("boom")
    with pytest.raises(RuntimeError) as caught, repository_errors():
        raise cause
    assert caught.value is cause


def test_http_error_preserves_status_and_detail():
    cause = HTTPException(422, detail="参数无效")
    with pytest.raises(HTTPException) as caught, repository_errors():
        raise cause
    assert caught.value is cause


def test_workbench_conflict_maps_409():
    with pytest.raises(HTTPException) as exc_info:
        with repository_errors():
            raise WorkbenchConflictError("冲突")
    assert exc_info.value.status_code == 409


def test_strip_to_required_trims():
    assert strip_to_required("  hi  ") == "hi"


def test_strip_to_required_empty_raises_default_msg():
    with pytest.raises(ValueError, match="不能为空"):
        strip_to_required("   ")


def test_strip_to_required_custom_msg():
    with pytest.raises(ValueError, match="Cannot be empty"):
        strip_to_required("  ", "Cannot be empty")


def test_collapse_whitespace_required():
    assert collapse_whitespace_required("  a   b  ") == "a b"


def test_collapse_whitespace_required_empty_raises():
    with pytest.raises(ValueError, match="不能为空"):
        collapse_whitespace_required(" \t ")


# ── 分页工具 ──────────────────────────────────────────────────────────────


def test_offset():
    assert offset(1, 20) == 0
    assert offset(3, 10) == 20


def test_total_pages():
    assert total_pages(0, 10) == 0
    assert total_pages(10, 10) == 1
    assert total_pages(23, 10) == 3


def test_paginated_payload_shape():
    payload = paginated_payload(["a", "b"], total=23, page=2, page_size=10)
    assert payload == {
        "items": ["a", "b"],
        "total": 23,
        "page": 2,
        "page_size": 10,
        "total_pages": 3,
    }


# ── best-analysis JOIN 片段 ───────────────────────────────────────────────


def test_best_analysis_join_left_default():
    sql = AnalysisQueries.best_analysis_join()
    assert sql.startswith("LEFT JOIN analysis a")
    assert "ELSE 999" in sql
    assert "LIMIT 1" in sql


def test_best_analysis_join_inner():
    assert AnalysisQueries.best_analysis_join("JOIN").startswith("JOIN analysis a")


@pytest.mark.parametrize(
    ("cause", "status"),
    [
        (WorkbenchNotFoundError("记录不存在"), 404),
        (pymysql.ProgrammingError(1146, "missing table"), 503),
    ],
)
def test_card_route_preserves_business_errors(monkeypatch, cause, status):
    repository = MagicMock()
    repository.get_card.side_effect = cause
    monkeypatch.setattr(cards, "_repository", lambda: repository)
    request = SimpleNamespace(state=SimpleNamespace(username="reader"))
    with pytest.raises(HTTPException) as error:
        cards.get_research_card(request, "card")
    assert error.value.status_code == status
    assert error.value.__cause__ is cause
    repository.get_card.assert_called_once_with("reader", "card")


def test_file_library_only_skips_missing_card_table(monkeypatch):
    repository = FileLibraryRepository()
    connection = MagicMock()
    monkeypatch.setattr(repository, "_connection", lambda: connection)
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = []
    cursor.execute.side_effect = [1, 1, 1, pymysql.ProgrammingError(1146, "missing table")]
    assert repository.list_files("reader") == []
    assert "workbench_research_cards" in cursor.execute.call_args.args[0]

    for error in (pymysql.ProgrammingError(1054, "unknown column"), RuntimeError("读取失败")):
        cursor.execute.side_effect = [1, 1, 1, error]
        with pytest.raises(type(error)) as exc:
            repository.list_files("reader")
        assert exc.value is error
        with pytest.raises(type(error)) as exc, cards._card_errors():
            raise error
        assert exc.value is error


@pytest.mark.parametrize(
    "model",
    [
        ConversationUpdateRequest,
        MemoryUpdateRequest,
        MemorySettingsUpdateRequest,
        ProjectUpdateRequest,
        ProjectMemoryUpdateRequest,
    ],
)
def test_update_requires_at_least_one_known_field(model):
    with pytest.raises(ValueError, match="至少提供一个要更新的字段"):
        model(unknown=True)


@pytest.mark.parametrize(
    ("model", "max_chars"),
    [(InitialMemoryRequest, 10000), (ProjectMemoryCreateRequest, 10000), (MemoryCreateRequest, 2000)],
)
def test_memory_fields_normalize_title_but_preserve_paragraphs(model, max_chars):
    item = model(title="  甲 \t 乙  ", content="  第一段\n\n第二段  ")
    assert item.title == "甲 乙"
    assert item.content == "第一段\n\n第二段"
    assert len(model(title="标题", content="文" * max_chars).content) == max_chars
    with pytest.raises(ValueError):
        model(title="标题", content="文" * (max_chars + 1))
    with pytest.raises(ValueError):
        model(title=" " * 120 + "甲", content="正文")
    with pytest.raises(ValueError, match="不能为空"):
        model(title="标题", content="  \t ")


def test_workbench_updates_keep_different_null_rules():
    with pytest.raises(ValueError, match="更新字段不能为 null"):
        ProjectMemoryUpdateRequest(content=None)
    assert ProjectMemoryUpdateRequest(is_active=False).is_active is False
    assert ProjectUpdateRequest(description="   ").model_dump(exclude_unset=True) == {
        "description": None
    }
    assert MemoryUpdateRequest(title=None).model_dump(exclude_unset=True) == {"title": None}
    assert ProjectCreateRequest(name="  甲    乙  ").name == "甲 乙"


@pytest.mark.parametrize("field", ["attachment_ids", "skill_ids"])
def test_message_rejects_duplicate_ids_after_whitespace_normalization(field):
    with pytest.raises(ValueError, match="不能重复选择"):
        MessageCreateRequest(content="消息", client_message_id="id", **{field: ["a", "  a"]})
