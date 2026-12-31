"""列出当前用户的文件库内容，核对访问权限后提供下载。"""

from __future__ import annotations

import mimetypes
from collections import Counter
from datetime import date
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response

from backend.common.api_response import ok
from backend.config.config import API_PREFIX
from backend.repositories.file_library_repository import FileLibraryRepository
from backend.routers.workbench_helpers import repository_errors

router = APIRouter(prefix=f"{API_PREFIX}/file-library", tags=["file-library"])


def _repository() -> FileLibraryRepository:
    return FileLibraryRepository.from_environment()


# 按文件类型、日期和用途筛选可见文件，用作对话附件时进一步限制可解析的格式。
@router.get("")
def list_file_library(
    request: Request,
    source: str | None = None,
    format: str | None = None,
    date_start: date | None = None,
    date_end: date | None = None,
    purpose: Literal["chat_attachment"] | None = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
):
    if date_start and date_end and date_start > date_end:
        raise HTTPException(status_code=400, detail="开始日期不能晚于结束日期")

    username = getattr(request.state, "username", None) or "admin"
    files = _repository().list_files(username)
    sources = sorted({item["source"] for item in files})
    formats = sorted({item["format"] for item in files})
    format_counts = Counter(item["format"] for item in files)
    summary_formats = sorted(format_counts.items(), key=lambda item: (-item[1], item[0]))
    summary = {
        "total": len(files),
        "uploaded": sum(item["kind"] == "upload" for item in files),
        "generated": sum(item["kind"] == "generated" for item in files),
        "formats": [
            {"format": file_format, "count": count} for file_format, count in summary_formats
        ],
    }

    filtered = files
    if purpose == "chat_attachment":
        filtered = [item for item in filtered if item["chat_mountable"]]
    if source:
        filtered = [item for item in filtered if item["source"] == source]
    if format:
        selected_format = format.upper().lstrip(".")
        filtered = [item for item in filtered if item["format"] == selected_format]
    if date_start:
        filtered = [
            item
            for item in filtered
            if item["created_at"] and item["created_at"][:10] >= date_start.isoformat()
        ]
    if date_end:
        filtered = [
            item
            for item in filtered
            if item["created_at"] and item["created_at"][:10] <= date_end.isoformat()
        ]

    total = len(filtered)
    offset = (page - 1) * page_size
    return ok(
        {
            "items": filtered[offset : offset + page_size],
            "total": total,
            "page": page,
            "page_size": page_size,
            "sources": sources,
            "formats": formats,
            "summary": summary,
        }
    )


@router.get("/download")
def download_file(
    request: Request,
    source: str = Query(...),
    record_id: str = Query(...),
):
    """下载已有个人文件；所有路径都先从当前用户拥有的记录解析。"""
    username = getattr(request.state, "username", None) or "admin"
    with repository_errors():
        filename, content = _repository().resolve_file(username, source, record_id, for_chat=False)

    if isinstance(content, bytes):
        encoded = quote(filename)
        return Response(
            content=content,
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded}"},
        )
    media_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    return FileResponse(content, filename=filename, media_type=media_type)
