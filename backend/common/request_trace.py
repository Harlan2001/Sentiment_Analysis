"""把请求 ID 传给调用审计，并在响应中返回同一 ID。"""

import re
import uuid
from contextvars import ContextVar

request_context = ContextVar("http_request_id", default=None)


class RequestTraceMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        """将请求标识绑定到当前异步上下文并写入响应头，请求结束后恢复原上下文。"""
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        value = (
            dict(scope.get("headers", []))
            .get(b"x-request-id", b"")
            .decode("ascii", errors="ignore")
        )
        request_id = value if re.fullmatch("[a-f0-9]{32}", value) else uuid.uuid4().hex
        token = request_context.set(request_id)

        async def traced_send(message):
            """在响应开始时写入本次请求编号，后续分块内容按原顺序透传。"""
            if message["type"] == "http.response.start":
                message = {
                    **message,
                    "headers": [
                        (k, v)
                        for k, v in message.get("headers", [])
                        if k.lower() != b"x-request-id"
                    ]
                    + [(b"x-request-id", request_id.encode())],
                }
            await send(message)

        try:
            await self.app(scope, receive, traced_send)
        finally:
            request_context.reset(token)
