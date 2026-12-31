"""对外提供舆情分析工具、新闻资源和结构化答案的 MCP 服务。"""

from backend.mcp_server.server import create_server

__all__ = ["create_server"]
