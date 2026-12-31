"""定义行情观测值、时间顺序、质量检查、资产覆盖率和验收快照格式。"""

from __future__ import annotations

from datetime import date, datetime
from math import isfinite
from typing import Literal
from urllib.parse import parse_qs, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CONTRACT_VERSION = "customer-market-v1"
MATRIX = {
    "cn_gov_bond": ("CN_GB_2Y", "CN_GB_5Y", "CN_GB_10Y", "CN_GB_30Y"),
    "credit_bond": ("AAA_MTN_1Y", "AAA_MTN_3Y", "AAA_MTN_5Y", "AAA_MTN_10Y"),
    "cn_treasury_futures": ("FUT_TS", "FUT_TF", "FUT_T", "FUT_TL"),
    "us_treasury": ("UST_2Y", "UST_5Y", "UST_10Y", "UST_30Y"),
}
DataState = Literal["available", "partial", "not_configured", "configuration_error", "timeout",
                    "missing_fields", "invalid_data",
                    "connection_error", "not_found"]


def aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("时间字段必须包含时区")
    return value


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    asset_scope: str
    instrument_id: str
    metric: Literal["yield", "open", "high", "low", "close", "settlement", "volume",
                    "open_interest", "member_long_short_ratio"]
    dataset_kind: Literal["curve_yield", "futures_price", "member_positions"]
    value: float | None
    unit: Literal["percent", "price_per_100_face", "contracts", "ratio"]
    observed_at: datetime
    observed_at_precision: Literal["date", "datetime"] = "datetime"
    available_at: datetime
    available_at_basis: Literal["source_published_at", "client_recorded_at", "first_seen_at_retrieval"]
    source: str = Field(min_length=1, max_length=100)
    source_version: str = Field(min_length=1, max_length=128)
    retrieved_at: datetime
    quality_status: Literal["available", "validation_only", "partial", "missing", "invalid"]
    quality_issues: list[str] = Field(default_factory=list, max_length=20)
    source_url: str | None = Field(default=None, max_length=1000)
    row_reference: str | None = Field(default=None, max_length=200)
    contract: str | None = Field(default=None, max_length=20, pattern=r"^(TS|TF|TL|T)\d{4}$")
    rating: str | None = None
    curve_type: str | None = None

    _times = field_validator("observed_at", "available_at", "retrieved_at")(aware)

    @field_validator("source_url")
    @classmethod
    def source_link_without_credentials(cls, value):
        if value:
            parsed = urlsplit(value)
            sensitive = {"token", "key", "api_key", "password", "access_token", "signature", "x-amz-credential", "x-amz-signature"}
            if parsed.username or parsed.password or sensitive & {k.lower() for k in parse_qs(parsed.query)}:
                raise ValueError("来源链接不得包含认证凭据")
        return value

    @model_validator(mode="after")
    def validate_semantics(self):
        """校验资产、指标、单位与时间顺序，避免用错误口径的观测参与计算。"""
        if self.instrument_id not in MATRIX.get(self.asset_scope, ()):
            raise ValueError("标的与资产范围不符")
        if not self.observed_at <= self.available_at <= self.retrieved_at:
            raise ValueError("观测、可获得、获取时间顺序不符")
        if self.value is not None and not isfinite(self.value):
            raise ValueError("行情值必须有限")
        if self.value is None and self.quality_status not in {"missing", "invalid"}:
            raise ValueError("缺值不能标为可用")
        if self.available_at_basis == "first_seen_at_retrieval":
            if self.quality_status == "available":
                raise ValueError("首次获取仅能作为验证可用时间，不能冒充历史可获得时间")
        if self.asset_scope != "cn_treasury_futures":
            if (self.dataset_kind, self.metric, self.unit) != ("curve_yield", "yield", "percent"):
                raise ValueError("曲线收益率口径不符")
            if self.value is not None and not -10 <= self.value <= 100:
                raise ValueError("收益率超出接口允许范围")
        else:
            if self.dataset_kind == "member_positions":
                if (self.metric, self.unit) != ("member_long_short_ratio", "ratio"):
                    raise ValueError("会员持仓不得映射为价格行情")
            elif self.dataset_kind == "futures_price":
                quantity = self.metric in {"volume", "open_interest"}
                if self.metric == "yield" or self.metric == "member_long_short_ratio":
                    raise ValueError("价格数据集的指标无效")
                if self.unit != ("contracts" if quantity else "price_per_100_face"):
                    raise ValueError("期货价格或数量单位不符")
                if self.contract is None:
                    raise ValueError("期货价格必须明确具体合约，不猜测主力或换月")
                if self.contract[:-4] != self.instrument_id.removeprefix("FUT_"):
                    raise ValueError("合约与品种不符")
            else:
                raise ValueError("期货数据集类型无效")
            if self.value is not None and self.value < 0:
                raise ValueError("期货价格和数量不能为负数")
            if self.unit == "contracts" and self.value is not None and self.value != int(self.value):
                raise ValueError("手数必须为整数")
        if self.asset_scope == "credit_bond" and (self.rating != "AAA" or self.curve_type != "medium_term_note"):
            raise ValueError("首批信用标的仅为 AAA 中短票曲线，须有评级与曲线类型")
        return self


def validate_batch_quality(records: list[Observation]):
    """拒绝同一时点的重复观测，按合约核对开高低收之间的关系。"""
    seen, bars = set(), {}
    for row in records:
        key = (row.instrument_id, row.metric, row.observed_at, row.contract)
        if key in seen:
            raise ValueError("同一批次观测版本重复，须由客户明确选择版本")
        seen.add(key)
        if row.dataset_kind == "futures_price" and row.value is not None:
            bar = bars.setdefault((row.instrument_id, row.observed_at, row.contract), {})
            bar[row.metric] = row.value
    for bar in bars.values():
        prices = [bar[k] for k in ["open", "close", "high", "low"] if k in bar]
        if ("high" in bar and bar["high"] < max(prices)
                or "low" in bar and bar["low"] > min(prices)):
            raise ValueError("期货 OHLC 高低价关系不一致")


class ValidationSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contract_version: Literal["customer-market-v1"] = CONTRACT_VERSION
    snapshot_key: str = Field(min_length=1, max_length=120, pattern=r"^[\w.-]+$")
    validation_cutoff_at: datetime
    observation_anchor_date: date
    purpose: Literal["one_time_functional_validation"] = "one_time_functional_validation"
    records: list[Observation] = Field(max_length=200)
    limitations: list[str] = Field(default_factory=list)

    _cutoff = field_validator("validation_cutoff_at")(aware)

    @model_validator(mode="after")
    def bounded(self):
        """先检查批次数据质量，再按观测身份和版本去重，遇到重复版本直接拒绝。"""
        validate_batch_quality(self.records)
        seen = set()
        for row in self.records:
            if row.retrieved_at > self.validation_cutoff_at:
                raise ValueError("观测获取晚于冻结截止时间")
            key = (row.instrument_id, row.metric, row.observed_at, row.contract, row.source_version)
            if key in seen:
                raise ValueError("重复观测版本")
            seen.add(key)
        return self


class DataReply(BaseModel):
    state: DataState
    message: str
    contract_version: str = CONTRACT_VERSION
    validation_cutoff_at: datetime | None = None
    observation_anchor_date: date | None = None
    records: list[Observation] = Field(default_factory=list)
    issues: list[str] = Field(default_factory=list)
    coverage: list[dict] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


def coverage(snapshot: ValidationSnapshot) -> list[dict]:
    """按资产和标的统计快照中有效指标的覆盖情况，标记缺少的观测。"""
    result = []
    for asset, instruments in MATRIX.items():
        for instrument in instruments:
            rows = [r for r in snapshot.records if r.instrument_id == instrument
                    and r.metric == ("close" if asset == "cn_treasury_futures" else "yield")
                    and r.value is not None and r.quality_status not in {"invalid", "missing"}]
            result.append({"asset_scope": asset, "instrument_id": instrument,
                           "state": "available" if rows else "insufficient_data",
                           "sample_count": len(rows),
                           "latest_observed_at": max((r.observed_at for r in rows), default=None),
                           "historical_point_in_time_verified": bool(rows) and all(
                               r.available_at_basis != "first_seen_at_retrieval" for r in rows),
                           "formal_training_qualified": False})
    return result
