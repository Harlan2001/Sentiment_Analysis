"""统一分页参数的范围和分页响应字段。"""

from __future__ import annotations

import math
from typing import Any, Dict, List, TypeVar

from fastapi import Query

T = TypeVar("T")


def page_param(default: int = 1) -> Any:
    """构造从 1 开始的页码参数。"""
    return Query(default, ge=1)


def page_size_param(default: int = 20, max_size: int = 100) -> Any:
    """将每页条数限制在 1 到指定上限之间。"""
    return Query(default, ge=1, le=max_size)


def limit_param(default: int = 50, max_size: int = 100) -> Any:
    """限制列表查询或游标分页单次可返回的最大条数。"""
    return Query(default, ge=1, le=max_size)


def offset(page: int, page_size: int) -> int:
    """根据页码与每页条数计算 SQL 查询偏移量。"""
    return (page - 1) * page_size


def total_pages(total: int, page_size: int) -> int:
    """页面总数；空结果返回 0。"""
    return math.ceil(total / page_size) if total > 0 else 0


def paginated_payload(
    items: List[T], total: int, page: int, page_size: int
) -> Dict[str, Any]:
    """按总数和每页条数计算总页数，连同当前页记录及页码一起返回。"""
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages(total, page_size),
    }
