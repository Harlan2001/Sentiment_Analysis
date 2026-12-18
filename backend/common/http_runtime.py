"""Explicit idle connection contract; no retries or request-deadline changes."""

import os

SERVER_KEEPALIVE_SECONDS = 10
CLIENT_KEEPALIVE_SECONDS = 5


def server_keepalive_seconds() -> int:
    value = int(os.getenv("UVICORN_TIMEOUT_KEEP_ALIVE", str(SERVER_KEEPALIVE_SECONDS)))
    if value <= CLIENT_KEEPALIVE_SECONDS:
        raise ValueError("Server keep-alive must exceed pooled client idle expiry (5s)")
    return value
