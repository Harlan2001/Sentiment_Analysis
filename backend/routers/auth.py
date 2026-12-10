"""Authentication endpoints, reusing the existing ``users`` table."""

import logging

import jwt
import pymysql
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from backend.auth.auth import (
    check_password,
    create_jwt_token,
    hash_password,
    login_rate_limited,
    normalize_role,
    password_needs_rehash,
    record_login_failure,
    record_login_success,
    verify_jwt_token,
)
from backend.auth.dependencies import extract_bearer_token
from backend.common.database import get_db_connection
from backend.config.config import (
    AGREEMENT_VERSION,
    API_PREFIX,
    AUTH_ENABLED,
    AUTH_PHONE_LOGIN,
    AUTH_REQUIRE_LOGIN_ALL,
    ROLE_ADMIN,
    WATERMARK_ENABLED,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix=f"{API_PREFIX}/auth", tags=["auth"])

_RATE_LIMIT_MESSAGE = "尝试过于频繁，请稍后再试"
_PHONE_GENERIC_FAILURE = "手机号未注册或已停用"
_SCHEMA_UNAVAILABLE = object()


class LoginRequest(BaseModel):
    username: str
    password: str
    accepted_agreement_version: str | None = None


class PhoneLoginRequest(BaseModel):
    phone: str
    accepted_agreement_version: str | None = None


class AgreementAcceptRequest(BaseModel):
    agreement_version: str


class LoginResponse(BaseModel):
    success: bool
    token: str | None = None
    username: str | None = None
    display_name: str | None = None
    is_admin: bool = False
    role: str = "member"
    user_id: str | None = None
    accepted_agreement_version: str | None = None
    message: str = ""


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _validate_agreement_version(accepted_version: str | None) -> str:
    cleaned = (accepted_version or "").strip()
    if not cleaned or cleaned != AGREEMENT_VERSION:
        raise HTTPException(
            status_code=400,
            detail=f"请先阅读并勾选同意最新《用户服务协议》《隐私保护政策》及《AI 投研免责声明》（{AGREEMENT_VERSION}）",
        )
    return cleaned


def _is_unknown_column_error(exc: Exception) -> bool:
    return isinstance(exc, pymysql.err.OperationalError) and bool(exc.args) and exc.args[0] == 1054


def _fetch_user_agreement_version(conn, user_id) -> str | None | object:
    """轻量读取用户最近签署的协议版本；若目标库尚未迁移该列，优雅降级避免阻断登录。"""
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT agreement_version FROM users WHERE id = %s",
                (user_id,),
            )
            row = cursor.fetchone()
    except Exception as exc:
        if _is_unknown_column_error(exc):
            logger.debug("users.agreement_version 列尚未迁移，跳过协议重签检查")
            return _SCHEMA_UNAVAILABLE
        raise
    if not row:
        return None
    if len(row) != 1:
        return _SCHEMA_UNAVAILABLE
    return row[0] if isinstance(row[0], str) and row[0].strip() else None


def _record_user_agreement(conn, user_id, version: str) -> bool:
    """轻量写入协议版本与签署时间到 users 表；未迁移列时降级记录日志而不中断登录。"""
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "UPDATE users SET agreement_version = %s, agreement_accepted_at = NOW() WHERE id = %s",
                (version, user_id),
            )
        conn.commit()
        return True
    except Exception as exc:
        if _is_unknown_column_error(exc):
            logger.warning("users.agreement_version 列尚未迁移，已跳过写入（请执行 sql/041_user_agreement_columns.sql）")
            return False
        raise


def _response(
    user_id,
    username,
    display_name,
    is_admin,
    db_role,
    accepted_agreement_version: str | None = None,
) -> LoginResponse:
    role = ROLE_ADMIN if is_admin else normalize_role(db_role)
    return LoginResponse(
        success=True,
        token=create_jwt_token(username, bool(is_admin), role),
        username=username,
        display_name=display_name or username,
        is_admin=bool(is_admin),
        role=role,
        user_id=str(user_id),
        accepted_agreement_version=accepted_agreement_version,
        message="登录成功",
    )


@router.post("/login", response_model=LoginResponse)
def login(request: Request, body: LoginRequest):
    if not AUTH_ENABLED:
        return LoginResponse(
            success=True,
            accepted_agreement_version=AGREEMENT_VERSION,
            message="免登录模式已启用",
        )
    accepted_version = _validate_agreement_version(body.accepted_agreement_version)
    client_ip = _client_ip(request)
    if login_rate_limited(client_ip, body.username):
        raise HTTPException(status_code=429, detail=_RATE_LIMIT_MESSAGE)
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT id, username, password, display_name, is_active,
                          COALESCE(is_admin, 0), COALESCE(NULLIF(role, ''), 'user')
                   FROM users WHERE username = %s""",
                (body.username,),
            )
            row = cursor.fetchone()
        if not row or not check_password(body.password, row[2]):
            record_login_failure(client_ip, body.username)
            raise HTTPException(status_code=401, detail="用户名或密码错误")
        if not row[4]:
            raise HTTPException(status_code=403, detail="账户已被禁用")
        # 旧明文密码首次成功登录时升级为哈希存储
        if password_needs_rehash(row[2]):
            with conn.cursor() as cursor:
                cursor.execute(
                    "UPDATE users SET password = %s WHERE id = %s",
                    (hash_password(body.password), row[0]),
                )
            conn.commit()
        _record_user_agreement(conn, row[0], accepted_version)
        record_login_success(client_ip, body.username)
        return _response(row[0], row[1], row[3], row[5], row[6], accepted_version)


@router.post("/login/phone", response_model=LoginResponse)
def login_by_phone(request: Request, body: PhoneLoginRequest):
    if not AUTH_ENABLED:
        return LoginResponse(
            success=True,
            accepted_agreement_version=AGREEMENT_VERSION,
            message="免登录模式已启用",
        )
    if not AUTH_PHONE_LOGIN:
        raise HTTPException(
            status_code=403, detail="手机号登录未启用，请使用账号密码登录"
        )
    accepted_version = _validate_agreement_version(body.accepted_agreement_version)
    client_ip = _client_ip(request)
    phone_identity = f"phone:{body.phone}"
    if login_rate_limited(client_ip, phone_identity):
        raise HTTPException(status_code=429, detail=_RATE_LIMIT_MESSAGE)
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT id, username, display_name, is_active,
                          COALESCE(is_admin, 0), COALESCE(NULLIF(role, ''), 'user')
                   FROM users WHERE phone = %s""",
                (body.phone,),
            )
            row = cursor.fetchone()
        # 统一报错信息，避免枚举已注册手机号
        if not row:
            record_login_failure(client_ip, phone_identity)
            raise HTTPException(status_code=401, detail=_PHONE_GENERIC_FAILURE)
        if not row[3]:
            raise HTTPException(status_code=403, detail="账户已被禁用")
        _record_user_agreement(conn, row[0], accepted_version)
        record_login_success(client_ip, phone_identity)
        return _response(row[0], row[1], row[2], row[4], row[5], accepted_version)


def _current_identity(username: str) -> dict | None:
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute(
                """SELECT id, username, display_name, is_active,
                          COALESCE(is_admin, 0), COALESCE(NULLIF(role, ''), 'user')
                   FROM users WHERE username = %s""",
                (username,),
            )
            row = cursor.fetchone()
        if not row:
            return None
        agreement_version = _fetch_user_agreement_version(conn, row[0])
        db_role = row[5]
        is_admin = bool(row[4])
        role = ROLE_ADMIN if is_admin else normalize_role(db_role)
        return {
            "id": str(row[0]),
            "username": row[1],
            "display_name": row[2] or row[1],
            "is_active": bool(row[3]),
            "role": role,
            "agreement_version": agreement_version,
        }


def _compliance_meta() -> dict:
    return {
        "latest_agreement_version": AGREEMENT_VERSION,
        "watermark_enabled": WATERMARK_ENABLED,
        "require_login_all": AUTH_REQUIRE_LOGIN_ALL,
    }


@router.get("/status")
def auth_status(request: Request):
    meta = _compliance_meta()
    if not AUTH_ENABLED:
        return {
            "auth_enabled": False,
            "authenticated": True,
            "is_admin": True,
            "role": ROLE_ADMIN,
            "user_id": None,
            "accepted_agreement_version": AGREEMENT_VERSION,
            "agreement_required": False,
            **meta,
        }
    token = extract_bearer_token(request)
    if not token:
        return {
            "auth_enabled": True,
            "authenticated": False,
            "accepted_agreement_version": None,
            "agreement_required": False,
            **meta,
        }
    try:
        payload = verify_jwt_token(token)
    except jwt.InvalidTokenError:
        return {
            "auth_enabled": True,
            "authenticated": False,
            "accepted_agreement_version": None,
            "agreement_required": False,
            **meta,
        }
    identity = _current_identity(payload.get("sub") or "")
    if not identity or not identity["is_active"]:
        return {
            "auth_enabled": True,
            "authenticated": False,
            "accepted_agreement_version": None,
            "agreement_required": False,
            **meta,
        }
    accepted = identity["agreement_version"]
    agreement_required = False if accepted is _SCHEMA_UNAVAILABLE else accepted != AGREEMENT_VERSION
    return {
        "auth_enabled": True,
        "authenticated": True,
        "username": identity["username"],
        "display_name": identity["display_name"],
        "is_admin": identity["role"] == ROLE_ADMIN,
        "role": identity["role"],
        "user_id": identity["id"],
        "accepted_agreement_version": None if accepted is _SCHEMA_UNAVAILABLE else accepted,
        "agreement_required": agreement_required,
        **meta,
    }


@router.post("/agreement/accept")
def accept_agreement(request: Request, body: AgreementAcceptRequest):
    """已登录用户在协议版本升级后执行一次性轻量确认。"""
    accepted_version = _validate_agreement_version(body.agreement_version)
    if not AUTH_ENABLED:
        return {
            "success": True,
            "accepted_agreement_version": accepted_version,
            "agreement_required": False,
        }
    username = getattr(request.state, "username", "")
    if not username or username == "anonymous":
        token = extract_bearer_token(request)
        if token:
            try:
                username = verify_jwt_token(token).get("sub") or ""
            except jwt.InvalidTokenError:
                username = ""
    if not username or username == "anonymous":
        raise HTTPException(status_code=401, detail="请先登录")
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT id, is_active FROM users WHERE username = %s", (username,))
            row = cursor.fetchone()
        if not row or not row[1]:
            raise HTTPException(status_code=401, detail="账户不可用，请重新登录")
        _record_user_agreement(conn, row[0], accepted_version)
    return {
        "success": True,
        "accepted_agreement_version": accepted_version,
        "agreement_required": False,
    }


@router.get("/me")
def current_user(request: Request):
    username = getattr(request.state, "username", "")
    identity = _current_identity(username) if username else None
    if not identity:
        raise HTTPException(status_code=401, detail="请先登录")
    out = {k: v for k, v in identity.items() if k != "agreement_version"}
    accepted = identity["agreement_version"]
    out["accepted_agreement_version"] = None if accepted is _SCHEMA_UNAVAILABLE else accepted
    return {"data": {**out, "authenticated": True}}