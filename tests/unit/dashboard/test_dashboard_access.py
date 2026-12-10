"""监控看板必须按 users.is_admin 做后端鉴权，不能只隐藏前端入口。"""

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from backend.config.config import API_PREFIX
from backend.dashboard.helpers import admin_check
from backend.routers.dashboard import router

# 仅行为上报允许非管理员写入；dashboard 的所有读取接口均要求管理员。
# 新增 dashboard 路由时必须显式归类，避免无意中把指标开放给普通用户。
NON_ADMIN_ROUTES = {
    ("POST", f"{API_PREFIX}/dashboard/behavior/batch"),
}


def test_admin_check_uses_is_admin_not_role():
    assert admin_check(SimpleNamespace(state=SimpleNamespace(is_admin=True))) is True

    # 即使历史 role 字符串是 admin，只要 is_admin!=1 也不能访问。
    for request_state in (
        SimpleNamespace(is_admin=False, role="admin"),
        SimpleNamespace(is_admin=False, role="manager"),
        SimpleNamespace(role="admin"),
    ):
        with pytest.raises(HTTPException) as exc_info:
            admin_check(SimpleNamespace(state=request_state))
        assert exc_info.value.status_code == 403


def test_every_global_dashboard_route_requires_admin():
    unprotected = []

    for route in router.routes:
        for method in route.methods - {"HEAD", "OPTIONS"}:
            if (method, route.path) in NON_ADMIN_ROUTES:
                continue
            dependency_calls = {dependency.call for dependency in route.dependant.dependencies}
            if admin_check not in dependency_calls:
                unprotected.append(f"{method} {route.path}")

    assert unprotected == []
