"""假 LLM 服务：供 E2E / 本地联调返回确定性的 OpenAI 兼容响应。

用途:
    - E2E 里把后端 LLM_BASE_URL 指向本服务, 让「新闻分析 → 对话」链路离线可测(不触真实 Kingstar)
    - 本地起: uv run uvicorn scripts.mock_llm_server:app --host 0.0.0.0 --port 8080

行为:
    - POST /v1/chat/completions (OpenAI 兼容):
        * stream=false  按真实 P2/P3/综合契约返回标记的确定性测试 JSON
        * stream=true   返回 SSE 增量(逐 delta 完成一次对话回复)
    - GET  /health  存活探针

安全: 本服务只读取请求体返回固定内容, 不产生任何外部效应。
"""

from __future__ import annotations

import json
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.responses import StreamingResponse

app = FastAPI(title="mock-llm-server")

# 三阶段新闻分析的固定响应（OpenAI 响应 content 为 JSON 字符串）
FIXED_EVENT_EXTRACTION = {
    "summary": "央行宣布降息，宽松预期支撑债市（mock LLM 固定响应）。",
    "triggers": [{"event": "央行宣布降息", "evidence": "新闻标题与正文"}],
    "economic_variables": ["流动性", "货币政策", "利率预期"],
    "uncertainties": [],
    "insufficient_information": False,
}

FIXED_FACTOR_LINKING = {
    "factors": [
        {
            "code": "RATE",
            "name": "利率",
            "category": "MACRO",
            "type": "quantitative",
            "direction": "positive",
            "logic_impact": "降息 → 流动性宽松 → 收益率下行",
            "is_new_discovery": False,
        }
    ]
}

FIXED_DECISION = {
    "direction": "positive",
    "horizon": "短期",
    "reason": "降息预期支撑债市（mock LLM 固定响应）",
    "dominant_logic": "货币政策宽松主导利率下行",
    "conflicts": [],
}

# 兼容直接引用旧常量的脚本
FIXED_ANALYSIS = {
    **FIXED_DECISION,
    "factors": FIXED_FACTOR_LINKING["factors"],
}


def _analysis_payload(messages: list[dict]) -> dict:
    prompt = "\n".join(
        str(message.get("content", ""))
        for message in messages
        if message.get("role") == "user"
    )
    system = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "system")
    if "规范化为一个公共事件" in prompt:
        title = re.search(r"^标题：(.*)$", prompt, re.MULTILINE).group(1)
        return {"canonical_title": title, "family_title": title, "event_type": "policy",
                "fact_state": "fact", "summary": "明确标记的模拟政策证据，不是真实研判",
                "event_time": None, "event_time_precision": "unknown", "is_material_update": False}
    if '输出 {"impacts": [...]}' in prompt:
        evidence = "E" + re.search(r"证据：E(\d+)", prompt).group(1)
        scope = next(scope for scope, marker in {
            "cgb": "独立分析中国国债收益率", "credit": "独立分析证据支持的中国信用债",
            "futures": "独立分析中国国债期货价格", "ust": "独立分析美债收益率",
        }.items() if marker in system)
        instruments = {"cgb": ["10Y"], "credit": ["ALL"], "futures": ["T"],
                       "ust": ["2Y", "5Y", "10Y", "30Y"]}[scope]
        return {"impacts": [{
            "instrument_id": instrument, "target_metric": {"cgb": "yield", "credit": "credit_spread",
                "futures": "futures_price", "ust": "yield"}[scope],
            "target_direction": "up" if scope == "futures" else "down", "market_effect": "bullish",
            "analysis_state": "impact_identified", "horizon": "short", "strength": 0.6,
            "confidence": 0.7, "reason": "模拟证据支持政策传导（仅供测试）",
            "transmission_path": ["模拟政策", "模拟流动性传导"], "invalidations": ["模拟前提失效"],
            "decomposition": {}, "evidence_refs": [evidence],
        } for instrument in instruments]}
    if "你是固定收益研究因子分析器" in system or "P2" in system:
        try:
            data = json.loads(prompt)
        except json.JSONDecodeError:
            data = {}
        if "approved_applications" in data:
            return {"overall_summary": "模拟事件的多资产政策传导，不是真实投资判断",
                    "assessments": [{"impact_id": i["id"], "reason": "根据模拟证据归纳传导逻辑",
                        "dominant_logic": "模拟政策传导", "information_gaps": [],
                        "evidence_ids": i["evidence_ids"], "application_ids": [a["application_id"]
                            for a in data["approved_applications"] if a["impact_id"] == i["id"]]}
                        for i in data["impacts"]], "cross_asset_notes": []}
        if "proposals" in data:
            return {"reviews": [{"candidate_key": f["key"], "impact_id": a["impact_id"],
                "outcome": "approved", "reason": "独立核对模拟证据", "evidence_ids": a["evidence_ids"]}
                for f in data["proposals"] for a in f["applications"]]}
        if {"event", "evidence", "impacts"} <= data.keys():
            applications = [{k: i[k] for k in ("asset_scope", "instrument_id", "target_metric",
                "horizon", "target_direction", "evidence_ids")} | {"impact_id": i["id"]}
                for i in data["impacts"] if i["analysis_state"] == "impact_identified"
                and i["target_direction"] in {"up", "down"}]
            return {"factors": [{"key": "F1", "namespace": "public", "category": "POLICY",
                "raw_factor_label": data["event"]["canonical_title"][:70] + "政策传导",
                "applications": applications}] if applications else []}
    if "【阶段2：因子匹配与传导】" in prompt:
        return FIXED_FACTOR_LINKING
    if "【阶段3：方向与冲突汇总】" in prompt:
        return FIXED_DECISION
    return FIXED_EVENT_EXTRACTION

# 流式对话逐段内容(mock 一条简短回复)
STREAM_CHUNKS = ["当前债市情绪以", "利多为主，", "需关注财政供给节奏。"]


def _sse(data: dict) -> str:
    """包装为 SSE data 帧(不带 event 字段, openai SDK 直接读 data)。"""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/v1/chat/completions")
async def chat_completions(request: Request):
    body = await request.json()
    if body.get("stream"):
        async def gen():
            for chunk in STREAM_CHUNKS:
                yield _sse(
                    {
                        "id": "mock-stream",
                        "object": "chat.completion.chunk",
                        "choices": [{"index": 0, "delta": {"content": chunk}}],
                    }
                )
            yield "data: [DONE]\n\n"

        return StreamingResponse(gen(), media_type="text/event-stream")

    return JSONResponse(
        {
            "id": "mock-1",
            "object": "chat.completion",
            "model": body.get("model", "mock-model"),
            "choices": [
                {
                    "index": 0,
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(
                            _analysis_payload(body.get("messages", [])),
                            ensure_ascii=False,
                        ),
                    },
                    "finish_reason": "stop",
                }
            ],
            "usage": {"prompt_tokens": 8, "completion_tokens": 16, "total_tokens": 24},
        }
    )
