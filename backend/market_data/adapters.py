"""Bounded customer HTTP adapter. No schedules, retries, secret echo or writes."""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from backend.market_data.contracts import (
    DataReply,
    Observation,
    ValidationSnapshot,
    aware,
    coverage,
    validate_batch_quality,
)


class CustomerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str
    source: str = Field(min_length=1, max_length=100)
    auth_mode: str = "bearer"
    credential_env: str = "CUSTOMER_MARKET_TOKEN"
    username_env: str = "CUSTOMER_MARKET_USERNAME"
    api_key_header: str = "X-API-Key"
    timeout_seconds: float = Field(default=10, ge=1, le=30)
    max_response_bytes: int = Field(default=1000000, ge=1024, le=2000000)
    records_path: str = "records"
    field_map: dict[str, str] = Field(default_factory=dict)
    static_fields: dict = Field(default_factory=dict)
    instrument_map: dict[str, str] = Field(default_factory=dict)
    asset_map: dict[str, str] = Field(default_factory=dict)
    allow_loopback_http: bool = False

    @model_validator(mode="after")
    def validate_configuration(self):
        parsed = urlsplit(self.url)
        if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.scheme != "https" and not (
                    self.allow_loopback_http and parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"})):
            raise ValueError("客户端点须使用无凭据、无查询参数的 HTTPS URL")
        if self.auth_mode not in {"bearer", "api_key", "basic", "none"}:
            raise ValueError("不支持的认证方式")
        for name in [self.credential_env, self.username_env]:
            if not re.fullmatch(r"[A-Z][A-Z0-9_]{0,99}", name):
                raise ValueError("凭据只能通过环境变量名引用")
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9-]{0,63}", self.api_key_header) or self.api_key_header.lower() in {"host", "cookie", "content-length"}:
            raise ValueError("API Key header 无效")
        fields = set(Observation.model_fields)
        if set(self.field_map) - fields or set(self.static_fields) - fields:
            raise ValueError("映射中包含未知规范字段")
        if set(self.static_fields) & {"value", "observed_at", "available_at", "retrieved_at", "quality_status"}:
            raise ValueError("禁止通过常量伪造行情、时间或质量状态")
        for path in [self.records_path, *self.field_map.values()]:
            if not re.fullmatch(r"[\w-]+(?:\.[\w-]+)*", path):
                raise ValueError("字段路径只支持对象键的点号映射")
        return self


def load_customer_config() -> CustomerConfig | None:
    name = os.getenv("CUSTOMER_MARKET_CONFIG_FILE", "").strip()
    if not name:
        return None
    path = Path(name)
    if path.stat().st_size > 50000:
        raise ValueError("配置文件超出大小限制")
    return CustomerConfig.model_validate_json(path.read_text(encoding="utf-8-sig"))


def nested(value: dict, path: str):
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            raise KeyError(path)
        value = value[key]
    return value


class CustomerHTTPAdapter:
    def __init__(self, config: CustomerConfig, *, transport=None):
        self.config = config
        self.transport = transport

    def credentials(self):
        cfg = self.config
        headers, auth = {"Accept": "application/json"}, None
        if cfg.auth_mode != "none":
            secret = os.getenv(cfg.credential_env, "")
            if not secret:
                raise ValueError("未配置客户数据认证凭据")
            if cfg.auth_mode == "bearer":
                headers["Authorization"] = "Bearer " + secret
            elif cfg.auth_mode == "api_key":
                headers[cfg.api_key_header] = secret
            else:
                username = os.getenv(cfg.username_env, "")
                if not username:
                    raise ValueError("未配置客户数据认证用户名")
                auth = httpx.BasicAuth(username, secret)
        return headers, auth

    def read(self, *, cutoff: datetime, asset_scope: str | None = None, limit: int = 64) -> DataReply:
        aware(cutoff)
        if not 1 <= limit <= 200:
            raise ValueError("客户请求条数须在 1..200")
        try:
            headers, auth = self.credentials()
        except ValueError:
            return DataReply(state="configuration_error", message="请配置客户数据认证环境变量")
        params = {"validation_cutoff_at": cutoff.isoformat(), "limit": limit}
        if asset_scope:
            params["asset_scope"] = asset_scope
        started = time.monotonic()
        try:
            with httpx.Client(timeout=self.config.timeout_seconds, transport=self.transport,
                              follow_redirects=False, trust_env=False) as client:
                with client.stream("GET", self.config.url, params=params, headers=headers, auth=auth) as response:
                    if response.status_code in {401, 403}:
                        return DataReply(state="unauthorized" if response.status_code == 401 else "forbidden",
                                         message="客户数据认证失败" if response.status_code == 401 else "客户数据账户无权读取该数据")
                    if response.status_code != 200:
                        return DataReply(state="connection_error", message="客户数据端点未返回成功响应")
                    body = bytearray()
                    for chunk in response.iter_bytes():
                        if time.monotonic() - started > self.config.timeout_seconds:
                            raise httpx.ReadTimeout("response deadline exceeded")
                        body.extend(chunk)
                        if len(body) > self.config.max_response_bytes:
                            return DataReply(state="invalid_data", message="客户响应超出大小限制")
            retrieved = datetime.now(timezone.utc)
            raw = nested(json.loads(body), self.config.records_path)
            if not isinstance(raw, list) or len(raw) > limit:
                return DataReply(state="invalid_data", message="客户记录列表或数量不符合约定")
        except httpx.TimeoutException:
            return DataReply(state="timeout", message="客户数据连接超时，请核对端点和网络")
        except httpx.HTTPError:
            return DataReply(state="connection_error", message="客户数据连接失败，请核对网络与证书")
        except (ValueError, KeyError):
            return DataReply(state="missing_fields", message="客户响应缺少约定的记录列表")
        version = "sha256:" + hashlib.sha256(body).hexdigest()
        records, issues = [], []
        missing = False
        for index, item in enumerate(raw):
            try:
                if not isinstance(item, dict):
                    raise ValueError("record object required")
                mapped = {}
                for key in Observation.model_fields:
                    try:
                        mapped[key] = nested(item, self.config.field_map.get(key, key))
                    except KeyError:
                        if key in self.config.field_map:
                            raise
                mapped = {**self.config.static_fields, **mapped}
                mapped.setdefault("source", self.config.source)
                mapped.setdefault("source_version", version)
                mapped["retrieved_at"] = retrieved
                mapped["asset_scope"] = self.config.asset_map.get(mapped.get("asset_scope"), mapped.get("asset_scope"))
                mapped["instrument_id"] = self.config.instrument_map.get(mapped.get("instrument_id"), mapped.get("instrument_id"))
                record = Observation.model_validate(mapped)
                if record.available_at > cutoff or record.observed_at > cutoff:
                    raise ValueError("record after cutoff")
                if asset_scope and record.asset_scope != asset_scope:
                    raise ValueError("unexpected asset")
                records.append(record)
            except KeyError:
                missing = True
                issues.append(f"row_{index}:missing_mapped_field")
            except ValidationError as exc:
                missing = missing or any(e["type"] == "missing" for e in exc.errors())
                issues.append(f"row_{index}:schema_or_quality_violation")
            except (ValueError, TypeError):
                issues.append(f"row_{index}:scope_or_time_violation")
        if issues:
            return DataReply(state="missing_fields" if missing else "invalid_data",
                             message="客户数据未通过字段或质量校验；未接纳该批次", issues=issues)
        try:
            validate_batch_quality(records)
        except ValueError:
            return DataReply(state="invalid_data", message="客户数据重复或 OHLC 关系不合格；未接纳该批次")
        partial = not records or any(r.value is None or r.quality_status in {"invalid", "missing", "partial"} for r in records)
        return DataReply(state="partial" if partial else "available", message="客户数据接口读取及质量校验完成",
                         validation_cutoff_at=cutoff, records=records,
                         limitations=["此请求只读，不负责每日行情维护；数据资格不等于预测或交易资格"])


class FixedSampleAdapter:
    def __init__(self, snapshot: ValidationSnapshot):
        self.snapshot = snapshot

    def read(self) -> DataReply:
        matrix = coverage(self.snapshot)
        return DataReply(state="available" if all(r["state"] == "available" for r in matrix) else "partial",
                         message="固定近期功能验收快照；不代表实时行情", records=self.snapshot.records,
                         validation_cutoff_at=self.snapshot.validation_cutoff_at,
                         observation_anchor_date=self.snapshot.observation_anchor_date,
                         coverage=matrix, limitations=self.snapshot.limitations)
