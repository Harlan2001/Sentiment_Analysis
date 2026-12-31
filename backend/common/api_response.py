"""将成功结果包装为统一的 data 响应，供各业务路由共用。"""

from __future__ import annotations

from typing import Any, Dict


def ok(data: Any) -> Dict[str, Any]:
    """标准成功响应壳：``{"data": <payload>}``。"""
    return {"data": data}
