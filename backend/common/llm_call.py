"""复用兼容 OpenAI 协议的同步和异步客户端，统一请求重试、超时与用量记录。

客户端在首次调用时读取配置并缓存，避免导入模块时创建连接。"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional

import openai
from openai import AsyncOpenAI, OpenAI
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from backend.common.llm_budget import current_budget
from backend.common.llm_logger import log_llm_usage
from backend.config.config import (
    create_openai_async_http_client,
    create_openai_http_client,
    get_llm_api_key,
    get_llm_base_url,
)

_sync_client: Optional[OpenAI] = None
_sync_lock = threading.Lock()
_async_client: Optional[AsyncOpenAI] = None
_async_lock = threading.Lock()


def get_llm_client() -> Optional[OpenAI]:
    """获取缓存的同步 LLM 客户端；未配置 LLM_API_KEY / LLM_BASE_URL 时返回 None。"""
    global _sync_client
    if _sync_client is not None:
        return _sync_client
    with _sync_lock:
        if _sync_client is None:
            api_key, base_url = get_llm_api_key(), get_llm_base_url()
            if not (api_key and base_url):
                return None
            _sync_client = OpenAI(
                max_retries=0,
                api_key=api_key,
                base_url=base_url,
                http_client=create_openai_http_client(),
            )
    return _sync_client


def get_async_llm_client() -> Optional[AsyncOpenAI]:
    """获取缓存的异步 LLM 客户端；未配置密钥时返回 None。"""
    global _async_client
    if _async_client is not None:
        return _async_client
    with _async_lock:
        if _async_client is None:
            api_key, base_url = get_llm_api_key(), get_llm_base_url()
            if not (api_key and base_url):
                return None
            _async_client = AsyncOpenAI(
                max_retries=0,
                api_key=api_key,
                base_url=base_url,
                http_client=create_openai_async_http_client(),
            )
    return _async_client


def _chat_params(
    messages, provider_model, temperature, timeout, max_tokens, response_format, extra_body
):
    """同步和异步接口采用同一组请求字段，未指定的选项交给供应商处理。"""
    params = {
        "model": provider_model,
        "messages": messages,
        "temperature": temperature,
        "timeout": timeout,
        "max_tokens": max_tokens,
        "response_format": response_format,
        "extra_body": extra_body,
    }
    return {key: value for key, value in params.items() if value is not None}


def _single_attempt_client(client):
    """外部传入的客户端也关闭内部重试，确保每次实际请求都能独立记录。"""
    if client is None:
        raise RuntimeError("LLM 客户端未初始化（缺少 LLM_API_KEY / LLM_BASE_URL）")
    if callable(getattr(client, "with_options", None)):
        return client.with_options(max_retries=0)
    return client


def _start_request(client, params: dict, model_name: str, call_source: str):
    """在发送前预留批次预算，返回只负责本次请求的用量记录函数。"""
    guard = current_budget.get()
    if guard is not None:
        guard.before_request(params)
    started = time.monotonic()

    def record(*, response=None, error=None):
        # 先记下远端已发生的消耗。即使随后核对用量失败，也不丢失或重复登记本次请求。
        log_llm_usage(
            call_source=call_source,
            model_name=model_name,
            provider_model=params["model"],
            success=error is None,
            error_message=str(error) if error is not None else None,
            latency_ms=int((time.monotonic() - started) * 1000),
            response=response,
            error=error,
            endpoint=str(getattr(client, "base_url", "")),
        )
        if error is None and guard is not None:
            guard.after_request(response)

    return record


def llm_chat(
    messages: List[Dict[str, str]],
    *,
    model: str,
    provider_model: str,
    call_source: str,
    temperature: float = 0.7,
    timeout: float = 600.0,
    max_tokens: Optional[int] = None,
    response_format: Optional[Dict[str, str]] = None,
    extra_body: Optional[Dict[str, Any]] = None,
    client: Optional[OpenAI] = None,
) -> str:
    """同步请求一次对话，返回首条回复的文本并记录实际用量。"""
    client = _single_attempt_client(client if client is not None else get_llm_client())
    params = _chat_params(
        messages, provider_model, temperature, timeout, max_tokens, response_format, extra_body
    )
    record = _start_request(client, params, model, call_source)
    try:
        response = client.chat.completions.create(**params)
    except Exception as exc:
        record(error=exc)
        raise
    record(response=response)
    return response.choices[0].message.content or ""


async def _async_completion(
    client: AsyncOpenAI | None = None,
    *,
    call_source: str = "llm_transport_attempt",
    model_name: str | None = None,
    **params,
):
    """发送单次异步请求，保留完整响应供文本提取或结构化分析。"""
    client = _single_attempt_client(client if client is not None else get_async_llm_client())
    record = _start_request(client, params, model_name or params["model"], call_source)
    try:
        response = await client.chat.completions.create(**params)
    except Exception as exc:
        record(error=exc)
        raise
    record(response=response)
    return response


# 只对接口异常退避重试，最多发起三次请求。预算不足、用量异常时直接停止。
llm_completion_with_retry = retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type(openai.APIError),
    reraise=True,
)(_async_completion)


async def llm_chat_async(
    messages: List[Dict[str, str]],
    *,
    model: str,
    provider_model: str,
    call_source: str,
    temperature: float = 0.7,
    timeout: float = 600.0,
    max_tokens: Optional[int] = None,
    retry: bool = False,
    response_format: Optional[Dict[str, str]] = None,
    extra_body: Optional[Dict[str, Any]] = None,
    client: Optional[AsyncOpenAI] = None,
) -> str:
    """按调用方选择是否重试，成功后只返回首条回复的文本。"""
    send = llm_completion_with_retry if retry else _async_completion
    params = _chat_params(
        messages, provider_model, temperature, timeout, max_tokens, response_format, extra_body
    )
    response = await send(client, call_source=call_source, model_name=model, **params)
    return response.choices[0].message.content or ""
