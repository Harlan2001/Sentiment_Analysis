"""Content-free HTTP correlation and idle-close diagnostics."""

import json
import logging
import os
import re
import time
import uuid
from contextvars import ContextVar

from uvicorn.protocols.http.h11_impl import H11Protocol

request_context = ContextVar("http_request_id", default=None)
logger = logging.getLogger("http_connection_trace")


def enabled():
    return os.getenv("HTTP_CONNECTION_DIAGNOSTICS", "").lower() == "true"


class DiagnosticH11Protocol(H11Protocol):
    def timeout_keep_alive_handler(self):
        if enabled():
            logger.info(
                "idle_close %s",
                json.dumps(
                    {"peer_port": self.client[1] if self.client else None, "time": time.monotonic()}
                ),
            )
        super().timeout_keep_alive_handler()


class RequestTraceMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        value = (
            dict(scope.get("headers", []))
            .get(b"x-request-id", b"")
            .decode("ascii", errors="ignore")
        )
        request_id = value if re.fullmatch("[a-f0-9]{32}", value) else uuid.uuid4().hex
        token = request_context.set(request_id)
        started, status = time.monotonic(), 500

        async def traced_send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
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
            if enabled():
                logger.info(
                    "request_complete %s",
                    json.dumps(
                        {
                            "request_id": request_id,
                            "method": scope["method"],
                            "status": status,
                            "route": getattr(scope.get("route"), "path", "<unmatched>"),
                            "peer_port": (scope.get("client") or (None, None))[1],
                            "time": time.monotonic(),
                            "duration_ms": (time.monotonic() - started) * 1000,
                        }
                    ),
                )
            request_context.reset(token)
