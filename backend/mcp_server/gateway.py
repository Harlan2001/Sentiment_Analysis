"""通过 HTTP 调用已有的 FastAPI 接口，隔离 MCP 进程与数据库访问。"""

from __future__ import annotations

import os
from typing import Any

from backend.agent.client import BackendError, Client, NetworkError


class SentimentBackendGateway:
    def __init__(
        self,
        base_url: str | None = None,
        token: str | None = None,
        timeout: float = 650.0,
    ) -> None:
        self._client = Client(
            base_url=base_url
            or os.environ.get("SENTIMENT_INTERNAL_API_URL", "http://127.0.0.1:8000"),
            token=token or os.environ.get("SENTIMENT_INTERNAL_API_TOKEN"),
            timeout=timeout,
        )

    def _request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        body: Any = None,
    ) -> Any:
        """请求指定的 JSON 接口，解包业务响应中的 data 字段。"""
        try:
            _status, payload = self._client.request(
                method,
                path,
                query=query,
                body=body,
            )
        except BackendError as exc:
            raise RuntimeError(f"Sentiment API returned HTTP {exc.status}") from exc
        except NetworkError as exc:
            raise RuntimeError("Sentiment API is unavailable") from exc

        if isinstance(payload, dict) and set(payload) == {"data"}:
            return payload["data"]
        return payload

    def get(self, path: str, **query: Any) -> Any:
        """用 GET 读取指定接口的 JSON 结果。"""
        return self._request("GET", path, query=query)

    def post(self, path: str, body: Any = None, **query: Any) -> Any:
        """用 POST 提交参数并读取指定接口的 JSON 结果。"""
        return self._request("POST", path, query=query, body=body)
