"""解析 OpenAPI 文档，筛选助手可用的只读操作，生成对应工具定义和调用函数。"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any, Dict, List, Optional

from backend.agent.client import BackendError, NetworkError

logger = logging.getLogger(__name__)

# 数据模型


@dataclass
class Param:
    """OpenAPI 参数。"""

    name: str
    location: str  # 参数来源为路径、查询串或请求体。
    required: bool
    type: str  # 沿用接口定义，无法识别时使用 any。
    description: str = ""
    enum: Optional[List[Any]] = None


@dataclass
class Operation:
    """一个后端 API 操作。"""

    group: str
    name: str
    method: str
    path: str
    summary: str
    description: str
    params: List[Param] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.group} {self.name}"

    @property
    def tool_name(self) -> str:
        """提示词、工具声明和执行器使用相同的名称。"""
        return f"{self.group}_{self.name}".replace("-", "_")

    def path_params(self) -> List[Param]:
        return [p for p in self.params if p.location == "path"]

    def render_path(self, values: Dict[str, Any]) -> str:
        out = self.path
        for p in self.path_params():
            out = out.replace("{" + p.name + "}", urllib_quote(str(values[p.name])))
        return out


# 路径与名称映射

BUNDLED_SPEC = Path(__file__).resolve().parent / "data" / "openapi.json"

# 对外沿用的工具短名由请求方法和路径共同确定。
NAME_OVERRIDES: Dict[str, str] = {
    "GET /sapi/news": "list",
    "GET /sapi/news/{news_id}": "detail",
    "GET /sapi/news/{news_id}/yield": "yield",
    "POST /sapi/news/{news_id}/analyze": "analyze",
    "GET /sapi/factor/{factor_code}/news": "by-factor",
    "GET /sapi/factors": "list",
    "GET /sapi/factors/by-category/{category}": "by-category",
    "GET /sapi/forecast": "latest",
    "GET /sapi/forecast/history": "history",
    "GET /sapi/macro/signal": "signal",
    "GET /sapi/macro/signal/logs": "signal-logs",
    "POST /sapi/change/trigger": "trigger",
    "GET /sapi/change/snapshots": "snapshots",
    "POST /sapi/change/compare": "compare",
    "POST /sapi/internal/pipeline/trigger": "run",
    "POST /sapi/report/generate-prediction": "generate",
    "GET /sapi/graph-augment/job-by-news/{news_id}": "job-by-news",
    "POST /sapi/graph-augment/save": "save",
    "POST /sapi/chat": "ask",
}

# 将接口标签转换为命令分组。
GROUP_ALIASES: Dict[str, str] = {
    "graph-augment": "graph",
}


def urllib_quote(value: str) -> str:
    import urllib.parse

    return urllib.parse.quote(value, safe="")


def _schema_type(schema: Dict[str, Any]) -> str:
    if not isinstance(schema, dict):
        return "any"
    if "type" in schema:
        return schema["type"]
    if "enum" in schema:
        return "string"
    if "anyOf" in schema:
        for sub in schema["anyOf"]:
            if isinstance(sub, dict) and sub.get("type") != "null":
                return _schema_type(sub)
    if schema.get("allOf"):
        return _schema_type(schema["allOf"][0])
    return "any"


def _schema_enum(schema: Dict[str, Any]) -> Optional[List[Any]]:
    if not isinstance(schema, dict):
        return None
    if "enum" in schema:
        return schema["enum"]
    for key in ("anyOf", "allOf"):
        for sub in schema.get(key, []):
            if isinstance(sub, dict) and "enum" in sub:
                return sub["enum"]
    return None


def _resolve_ref(spec: Dict[str, Any], ref: str) -> Dict[str, Any]:
    node: Any = spec
    for part in ref.lstrip("#/").split("/"):
        if isinstance(node, dict):
            node = node.get(part, {})
        else:
            return {}
    return node if isinstance(node, dict) else {}


def derive_name(tag: str, path: str) -> str:
    """从路径推导操作名（当 NAME_OVERRIDES 中没有时使用）。"""
    segs = [s for s in path.strip("/").split("/") if s and s != "sapi"]
    conv: List[str] = []
    for s in segs:
        if s.startswith("{") and s.endswith("}"):
            conv.append("by-" + s[1:-1].replace("_", "-"))
        else:
            conv.append(s.replace("_", "-"))
    norm_tag = tag.replace("_", "-")
    if conv and conv[0] == norm_tag:
        conv = conv[1:]
    return "-".join(conv) if conv else norm_tag


# 解析接口规范


class Spec:
    """从 OpenAPI 文档构建的操作模型。"""

    def __init__(self, raw: Dict[str, Any]):
        self.raw = raw
        self.title = raw.get("info", {}).get("title", "backend")
        self.version = raw.get("info", {}).get("version", "?")
        self.operations: List[Operation] = []
        self.groups: Dict[str, List[Operation]] = {}
        self._build()

    def _build(self) -> None:
        """遍历接口规范，把每个请求方法和路径登记为操作，并按业务分组。"""
        seen: Dict[str, set] = {}
        for path, methods in sorted(self.raw.get("paths", {}).items()):
            if path in ("/health", "/openapi.json"):
                continue
            for method, op in methods.items():
                if method.lower() not in ("get", "post", "put", "patch", "delete"):
                    continue
                tag = (op.get("tags") or ["general"])[0]
                group = GROUP_ALIASES.get(tag, tag).replace("_", "-")
                op_id = f"{method.upper()} {path}"
                name = NAME_OVERRIDES.get(op_id) or derive_name(tag, path)
                bucket = seen.setdefault(group, set())
                if name in bucket:
                    name = f"{name}-{method.lower()}"
                bucket.add(name)

                params = self._params(op)
                operation = Operation(
                    group=group,
                    name=name,
                    method=method.upper(),
                    path=path,
                    summary=op.get("summary", ""),
                    description=(op.get("description") or "").strip(),
                    params=params,
                )
                self.operations.append(operation)
                self.groups.setdefault(group, []).append(operation)

    def _params(self, op: Dict[str, Any]) -> List[Param]:
        """合并路径参数、查询参数和请求体属性，展开引用并保留必填信息。"""
        out: List[Param] = []
        for p in op.get("parameters", []):
            schema = p.get("schema", {})
            out.append(
                Param(
                    name=p["name"],
                    location=p["in"],
                    required=bool(p.get("required")),
                    type=_schema_type(schema),
                    description=p.get("description", ""),
                    enum=_schema_enum(schema),
                )
            )
        rb = op.get("requestBody")
        if rb:
            js = rb.get("content", {}).get("application/json", {}).get("schema", {})
            if isinstance(js, dict) and "$ref" in js:
                js = _resolve_ref(self.raw, js["$ref"])
            props = js.get("properties", {}) if isinstance(js, dict) else {}
            required_names = set(js.get("required", [])) if isinstance(js, dict) else set()
            for pname, pschema in props.items():
                out.append(
                    Param(
                        name=pname,
                        location="body",
                        required=pname in required_names,
                        type=_schema_type(pschema),
                        description=(
                            pschema.get("description", "") if isinstance(pschema, dict) else ""
                        ),
                        enum=_schema_enum(pschema),
                    )
                )
        return out


def load_spec() -> Spec:
    """读取随项目发布的 OpenAPI 文档。"""
    with open(BUNDLED_SPEC, "r", encoding="utf-8") as fh:
        return Spec(json.load(fh))


# 助手工具生成

_TOOL_TYPES = {"string", "integer", "number", "boolean", "array", "object"}
_AGENT_EXCLUDED_GROUPS = {"auth", "dashboard", "report", "pipeline"}


def filter_agent_operations(spec: Spec) -> List[Operation]:
    """仅选择 GET 接口，排除认证、看板、报告与流水线分组。"""
    return [
        op
        for op in spec.operations
        if op.method == "GET" and op.group not in _AGENT_EXCLUDED_GROUPS
    ]


def generate_tool_definitions(ops: List[Operation]) -> List[dict]:
    """将接口列表转换为模型可识别的工具名称、说明和参数定义。"""
    tools: List[dict] = []
    for op in ops:
        properties: Dict[str, dict] = {}
        required: List[str] = []
        for p in op.params:
            prop: dict = {
                "type": p.type if p.type in _TOOL_TYPES else "string",
                "description": p.description or p.name,
            }
            if p.enum:
                prop["enum"] = p.enum
            properties[p.name] = prop
            if p.required:
                required.append(p.name)

        tools.append(
            {
                "type": "function",
                "function": {
                    "name": op.tool_name,
                    "description": op.summary or op.description or f"{op.group} {op.name}",
                    "parameters": {
                        "type": "object",
                        "properties": properties,
                        "required": required,
                    },
                },
            }
        )
    return tools


def generate_tool_executors(ops: List[Operation], client) -> dict[str, Callable[..., dict]]:
    """把每个工具名绑定到对应的接口，避免循环结束后所有工具都指向最后一个操作。"""

    def execute(op: Operation, /, **kwargs) -> dict:
        """区分路径参数和查询参数，将网络及接口异常转为助手可读的错误信息。"""
        try:
            values = {key: value for key, value in kwargs.items() if value is not None}
            query = {
                p.name: values[p.name]
                for p in op.params
                if p.location == "query" and p.name in values
            }
            _, data = client.request(op.method, op.render_path(values), query=query)
            return data if isinstance(data, dict) else {"data": data}
        except BackendError as exc:
            return {"error": f"后端返回 HTTP {exc.status}: {exc.body}"}
        except NetworkError as exc:
            return {"error": f"无法连接后端: {exc}"}
        except Exception as exc:
            logger.exception("工具 %s 执行异常", op.tool_name)
            return {"error": f"工具执行异常: {exc}"}

    return {op.tool_name: partial(execute, op) for op in ops}
