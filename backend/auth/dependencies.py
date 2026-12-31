"""解析内部服务、登录用户和只读访客的身份，根据路径和请求方法校验访问权限。"""

import os

import jwt
from fastapi import Request
from fastapi.responses import JSONResponse

from backend.auth.auth import normalize_role, verify_jwt_token
from backend.common.database import get_db_connection
from backend.config.config import API_PREFIX, AUTH_ENABLED

# 公开路径：仅放行登录/健康检查/文档。写操作一律不在此放行；
# 内部流水线触发端接口改走 INTERNAL_TOKEN 鉴权（见下方中间件逻辑），勿放回此集合。
PUBLIC_PATHS = {
    f"{API_PREFIX}/auth/login",
    f"{API_PREFIX}/auth/login/phone",
    f"{API_PREFIX}/auth/status",
    f"{API_PREFIX}/workbench/conversations/visitor-chat",
    "/health",
    "/docs",
    "/openapi.json",
    "/redoc",
    f"{API_PREFIX}/mcp/feishu/callback",
}

# 对话工具请求内部接口时携带 SENTIMENT_INTERNAL_API_TOKEN，中间件验证后授予管理员身份。
INTERNAL_TOKEN = os.environ.get("SENTIMENT_INTERNAL_API_TOKEN")

# 只读方法：匿名访客仅放行这些方法（数据可浏览），写操作/管理接口仍需登录
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _load_current_identity(username: str) -> dict[str, object] | None:
    """读取账号的当前状态，避免把 JWT 中的历史状态当作实时权限。"""
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT is_active, COALESCE(is_admin, 0),
                          COALESCE(NULLIF(role, ''), 'user')
                   FROM users WHERE username = %s""",
                (username,),
            )
            row = cursor.fetchone()
    if not row:
        return None
    is_admin = bool(row[1])
    return {
        "is_active": bool(row[0]),
        "is_admin": is_admin,
        "role": "admin" if is_admin else normalize_role(row[2]),
    }


def extract_bearer_token(request: Request) -> str | None:
    """从 Authorization header 提取 Bearer token；
    SSE/EventSource 不支持自定义 header，兜底从 query param ?token= 获取。"""
    auth_header = request.headers.get("Authorization")
    if auth_header:
        parts = auth_header.split(" ", 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip()
    return request.query_params.get("token")


async def auth_middleware(request: Request, call_next):
    """区分公开请求、内部服务和登录用户，按访问路径及登录配置限制访客权限。"""
    if not AUTH_ENABLED:
        # 免登录时统一以管理员身份统计用量。
        request.state.username = "admin"
        request.state.is_admin = True
        request.state.role = "admin"
        return await call_next(request)

    # 公开路径跳过认证
    path = request.url.path
    if path in PUBLIC_PATHS or path.startswith(("/docs", "/openapi")):
        return await call_next(request)

    # OPTIONS 预检请求放行
    if request.method == "OPTIONS":
        return await call_next(request)

    # 常规请求从认证头读取令牌，事件流连接也支持从查询参数读取。
    token = extract_bearer_token(request)

    # 助手通过内部服务令牌调用后端，使用独立的服务身份。
    if INTERNAL_TOKEN and token == INTERNAL_TOKEN:
        request.state.username = "internal-service"
        request.state.is_admin = True
        request.state.role = "admin"
        return await call_next(request)

    # 访客只允许读取和预检请求。
    def _as_anonymous_reader():
        request.state.username = "anonymous"
        request.state.is_admin = False
        request.state.role = "visitor"
        return call_next(request)

    if not token:
        if request.method in SAFE_METHODS:
            return await _as_anonymous_reader()
        return JSONResponse(status_code=401, content={"detail": "未登录，请先登录"})

    try:
        payload = verify_jwt_token(token)
    except jwt.InvalidTokenError:
        # token 无效（过期等）：只读请求按访客放行，写操作仍要求重新登录
        if request.method in SAFE_METHODS:
            return await _as_anonymous_reader()
        return JSONResponse(
            status_code=401, content={"detail": "登录已过期，请重新登录"}
        )

    username = payload.get("sub")
    if not username:
        # 缺少 sub 声明的 token 视为无效
        if request.method in SAFE_METHODS:
            return await _as_anonymous_reader()
        return JSONResponse(
            status_code=401, content={"detail": "登录已过期，请重新登录"}
        )

    identity = _load_current_identity(username)
    if not identity or not identity["is_active"]:
        return JSONResponse(
            status_code=403,
            content={"detail": "账户不存在或已停用，请重新登录"},
        )

    request.state.username = username
    request.state.is_admin = identity["is_admin"]
    request.state.role = identity["role"]
    return await call_next(request)
