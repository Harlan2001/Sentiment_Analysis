"""公司 DeepSeek API 的单次、零业务数据连通性验证。

脚本不连接数据库、不启动后台任务，只发送一个最多 64 输出 Token 的 JSON 请求。
真实调用同时要求审批环境变量和命令行确认，避免误触付费接口。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env", override=True)

EXPECTED_SHORT_MODEL = "deepseek"
EXPECTED_PROVIDER_MODEL = "deepseek-v4.1-flash-1017"
MAX_OUTPUT_TOKENS = 64
MAX_ESTIMATED_COST_CNY = 0.01


def _arguments() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="公司 DeepSeek API 单次连通性验证")
    parser.add_argument("--confirm-paid-call", action="store_true")
    return parser.parse_args()


def _approved() -> bool:
    return os.getenv("P8_EXTERNAL_LLM_APPROVED", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def main() -> None:
    args = _arguments()
    if not args.confirm_paid_call or not _approved():
        raise SystemExit(
            "[拒绝] 真实调用需要 P8_EXTERNAL_LLM_APPROVED=true "
            "且显式传入 --confirm-paid-call"
        )

    from backend.config.config import (
        create_openai_http_client,
        get_analysis_model_info,
        get_default_analysis_model_name,
        get_llm_api_key,
        get_llm_base_url,
    )

    short_model = get_default_analysis_model_name()
    if short_model != EXPECTED_SHORT_MODEL:
        raise SystemExit(
            f"[拒绝] ANALYSIS_MODEL_NAME 必须为 {EXPECTED_SHORT_MODEL}，当前为 {short_model!r}"
        )
    provider_model = str(get_analysis_model_info(short_model)["provider_model"])
    if provider_model != EXPECTED_PROVIDER_MODEL:
        raise SystemExit(
            f"[拒绝] provider model 必须为 {EXPECTED_PROVIDER_MODEL}，当前为 {provider_model!r}"
        )
    api_key = get_llm_api_key()
    base_url = get_llm_base_url()
    if not api_key or not base_url:
        raise SystemExit("[阻断] LLM Key 或 Base URL 未配置")

    http_client = create_openai_http_client()
    client = OpenAI(api_key=api_key, base_url=base_url, http_client=http_client)
    started = time.perf_counter()
    try:
        response = client.chat.completions.create(
            model=provider_model,
            messages=[
                {
                    "role": "system",
                    "content": "只返回一个 JSON 对象，不要解释。",
                },
                {"role": "user", "content": '返回 {"status":"ok"}'},
            ],
            temperature=0,
            max_tokens=MAX_OUTPUT_TOKENS,
            response_format={"type": "json_object"},
            extra_body={"enable_thinking": False},
            timeout=120,
        )
    finally:
        client.close()

    latency_ms = round((time.perf_counter() - started) * 1000)
    actual_model = str(response.model or "")
    if not actual_model.startswith(EXPECTED_PROVIDER_MODEL):
        raise SystemExit(f"[阻断] 实际返回模型不符合预期: {actual_model!r}")
    content = response.choices[0].message.content or ""
    payload = json.loads(content)
    if payload.get("status") != "ok":
        raise SystemExit("[阻断] 最小 JSON 响应内容不符合预期")
    usage = response.usage
    if usage is None:
        raise SystemExit("[阻断] API 未返回 usage，停止后续业务测试")

    prompt_tokens = int(usage.prompt_tokens or 0)
    completion_tokens = int(usage.completion_tokens or 0)
    # 华北2公开按量原价：输入12元/百万Token、输出24元/百万Token。
    estimated_cost = prompt_tokens * 12 / 1_000_000 + completion_tokens * 24 / 1_000_000
    if estimated_cost > MAX_ESTIMATED_COST_CNY:
        raise SystemExit(f"[阻断] 单次连通性费用异常: {estimated_cost:.6f}元")

    print(
        json.dumps(
            {
                "status": "ok",
                "requested_model": provider_model,
                "actual_model": actual_model,
                "prompt_tokens": prompt_tokens,
                "completion_tokens": completion_tokens,
                "total_tokens": int(usage.total_tokens or 0),
                "latency_ms": latency_ms,
                "estimated_cost_cny": round(estimated_cost, 6),
                "max_cost_cny": MAX_ESTIMATED_COST_CNY,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
