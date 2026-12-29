"""Start the API for Playwright with an isolated test database and mock LLM.

Unlike the normal application entrypoint, this launcher prevents a local production
``.env`` from replacing the explicitly selected E2E environment. It never edits that
file and refuses every database name that does not end in ``_test``.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import dotenv
from dotenv import dotenv_values

BASE_DIR = Path(__file__).resolve().parent.parent
TEST_DB = os.getenv("MYSQL_TEST_DATABASE", "").strip()
if not re.fullmatch(r"[A-Za-z0-9_]+", TEST_DB) or not TEST_DB.endswith("_test"):
    raise SystemExit(f"[E2E refused] MYSQL_TEST_DATABASE must end in _test: {TEST_DB!r}")

file_values = dotenv_values(BASE_DIR / ".env")
for key, default in (
    ("MYSQL_HOST", "127.0.0.1"),
    ("MYSQL_PORT", "3306"),
    ("MYSQL_USER", "root"),
    ("MYSQL_PASSWORD", ""),
    ("MYSQL_CHARSET", "utf8mb4"),
):
    value = os.getenv(key) or file_values.get(key) or default
    os.environ[key] = str(value)

os.environ["MYSQL_DATABASE"] = TEST_DB
os.environ["MYSQL_TEST_DATABASE"] = TEST_DB
os.environ["LLM_API_KEY"] = "ci-dummy-key"
os.environ["LLM_BASE_URL"] = "http://127.0.0.1:8080/v1"
os.environ["OUTBOUND_PROXY_ENABLED"] = "false"
os.environ["AUTH_ENABLED"] = "false"

# backend.config.config calls load_dotenv(..., override=True) during import. The E2E
# environment above is now complete, so that second load must not restore production.
dotenv.load_dotenv = lambda *args, **kwargs: False  # type: ignore[assignment]

if __name__ == "__main__":
    print(f"[E2E] backend database={TEST_DB} host={os.environ['MYSQL_HOST']}:{os.environ['MYSQL_PORT']}")
    os.chdir(BASE_DIR)
    sys.path.insert(0, str(BASE_DIR))
    import uvicorn

    from backend.common import vector_store
    from backend.common.http_runtime import server_keepalive_seconds
    from backend.common.request_trace import DiagnosticH11Protocol

    def no_embedding_model():
        raise RuntimeError("E2E uses the local mock provider; embedding model execution is disabled")

    vector_store.get_faiss_store = no_embedding_model
    uvicorn.run("main:app", host="127.0.0.1", port=8000, reload=False,
                timeout_keep_alive=server_keepalive_seconds(), http=DiagnosticH11Protocol)
