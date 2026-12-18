import os

from backend.app import app  # noqa: F401 — used at runtime by uvicorn via "main:app"
from backend.common.http_runtime import server_keepalive_seconds
from backend.common.logging_config import get_uvicorn_log_config
from backend.common.request_trace import DiagnosticH11Protocol

if __name__ == "__main__":
    import uvicorn

    reload = os.getenv("UVICORN_RELOAD", "").lower() in ("1", "true", "yes")
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8000,
        reload=reload,
        log_config=get_uvicorn_log_config(),
        timeout_keep_alive=server_keepalive_seconds(),
        http=DiagnosticH11Protocol,
    )
