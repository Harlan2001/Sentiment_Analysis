"""P6 multi-asset research portfolio contracts.

These contracts are deliberately independent from the legacy RMB bond allocation
tables.  The legacy ``duration_years`` field has no duration type or source, so it
must not be adapted to ``modified_duration`` here.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator


class PortfolioMode(StrEnum):
    TARGET_ALLOCATION = "target_allocation"
    SIMULATED_POSITION = "simulated_position"


class AssetScope(StrEnum):
    CHINA_GOVERNMENT_BOND = "china_government_bond"
    CREDIT_BOND = "credit_bond"
    CHINA_GOVERNMENT_BOND_FUTURES = "china_government_bond_futures"
    US_TREASURY = "us_treasury"


class PositionDirection(StrEnum):
    LONG = "long"
    SHORT = "short"
    NEUTRAL_OR_NOT_APPLICABLE = "neutral_or_not_applicable"


class InputSource(StrEnum):
    MANUAL = "manual"
    LEGACY_CSV = "legacy_csv"
    VERSIONED_CSV = "versioned_csv"
    AUTHORIZED_INTERNAL = "authorized_internal"


class ParameterSource(StrEnum):
    MARKET = "market"
    VENDOR = "vendor"
    AUTHORIZED_INTERNAL = "authorized_internal"
    USER_ASSUMPTION = "user_assumption"


class DataQuality(StrEnum):
    VERIFIED = "verified"
    ASSUMPTION = "assumption"
    STALE = "stale"
    INSUFFICIENT = "insufficient"


class ResultState(StrEnum):
    MISSING_DATA = "missing_data"
    NORMAL = "normal"
    PARTIAL = "partial"
    DEGRADED = "degraded"
    NOT_CALCULABLE = "not_calculable"
    NOT_APPLICABLE = "not_applicable"
    NOT_ENABLED = "not_enabled"
    FAILED = "failed"


class RiskType(StrEnum):
    INTEREST_RATE = "interest_rate"
    CREDIT_SPREAD = "credit_spread"
    FUTURES_EXPOSURE = "futures_exposure"
    MARGIN = "margin"
    BASIS = "basis"
    FX = "fx"


class RiskFactor(StrEnum):
    CNY_GOVERNMENT_YIELD = "cny.government_yield"
    CNY_CREDIT_BENCHMARK_YIELD = "cny.credit_benchmark_yield"
    CNY_CREDIT_SPREAD = "cny.credit_spread"
    CFFEX_FUTURES_PRICE = "cffex.futures_price"
    CFFEX_FUTURES_YIELD = "cffex.futures_yield"
    CFFEX_BASIS = "cffex.basis"
    USD_TREASURY_YIELD = "usd.treasury_yield"
    USDCNY_SPOT = "fx.usdcny_spot"


_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_FUTURES_CONTRACT_RE = re.compile(r"^(TS|TF|T|TL)\d{4}$", re.IGNORECASE)


class ResearchPortfolioContract(BaseModel):
    id: str | None = None
    mode: PortfolioMode
    name: str = Field(min_length=1, max_length=128)
    base_currency: str = "CNY"
    hypothetical_capital: Decimal | None = Field(default=None, gt=0)
    as_of: datetime
    input_source: InputSource = InputSource.MANUAL
    version: int = Field(default=1, ge=1)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("name must not be blank")
        return value.strip()

    @field_validator("base_currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        value = value.upper()
        if not _CURRENCY_RE.fullmatch(value):
            raise ValueError("base_currency must be a three-letter ISO currency code")
        return value


class ResearchPositionContract(BaseModel):
    id: str | int | None = None
    asset_scope: AssetScope
    instrument_id: str = Field(min_length=1, max_length=128)
    position_direction: PositionDirection
    original_currency: str
    target_weight: Decimal | None = Field(default=None, gt=0, le=100)
    quantity: Decimal | None = Field(default=None, gt=0)
    face_value: Decimal | None = Field(default=None, gt=0)
    market_value: Decimal | None = Field(default=None, gt=0)
    cost_basis: Decimal | None = Field(default=None, gt=0)
    contract_count: int | None = Field(default=None, gt=0)
    notional_exposure: Decimal | None = None
    margin_amount: Decimal | None = Field(default=None, ge=0)
    data_as_of: datetime | None = None
    input_source: InputSource = InputSource.MANUAL
    input_parameter_json: dict[str, Any] = Field(default_factory=dict)
    data_quality: DataQuality = DataQuality.INSUFFICIENT
    version: int = Field(default=1, ge=1)

    @field_validator("instrument_id")
    @classmethod
    def clean_instrument(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("instrument_id must not be blank")
        return value.strip().upper()

    @field_validator("original_currency")
    @classmethod
    def validate_currency(cls, value: str) -> str:
        value = value.upper()
        if not _CURRENCY_RE.fullmatch(value):
            raise ValueError("original_currency must be a three-letter ISO currency code")
        return value

    def validate_for_mode(self, mode: PortfolioMode) -> None:
        if mode == PortfolioMode.TARGET_ALLOCATION:
            if self.target_weight is None:
                raise ValueError("target allocation positions require target_weight")
            if any(
                value is not None for value in (self.quantity, self.face_value, self.contract_count)
            ):
                raise ValueError(
                    "target allocation must not use quantity, face_value, or contract_count"
                )
            if self.position_direction != PositionDirection.NEUTRAL_OR_NOT_APPLICABLE:
                raise ValueError("target allocation direction must be neutral_or_not_applicable")
            return

        if self.position_direction not in (
            PositionDirection.LONG,
            PositionDirection.SHORT,
        ):
            raise ValueError("simulated positions require long or short direction")
        if self.asset_scope == AssetScope.CHINA_GOVERNMENT_BOND_FUTURES:
            if not _FUTURES_CONTRACT_RE.fullmatch(self.instrument_id):
                raise ValueError("futures positions require a concrete TS/TF/T/TL contract")
            if self.contract_count is None:
                raise ValueError("futures positions require contract_count")
            if self.target_weight is not None:
                raise ValueError("futures contract_count must not be treated as target_weight")
        elif all(value is None for value in (self.quantity, self.face_value, self.market_value)):
            raise ValueError(
                "simulated bond positions require quantity, face_value, or market_value"
            )


class PortfolioPositionsContract(BaseModel):
    portfolio: ResearchPortfolioContract
    positions: list[ResearchPositionContract] = Field(max_length=5000)

    @model_validator(mode="after")
    def validate_positions(self):
        for position in self.positions:
            position.validate_for_mode(self.portfolio.mode)
        if self.portfolio.mode == PortfolioMode.TARGET_ALLOCATION:
            total = sum(
                (position.target_weight or Decimal("0") for position in self.positions),
                Decimal("0"),
            )
            if total > Decimal("100"):
                raise ValueError("target weights must not exceed 100%")
        return self


class CashFlow(BaseModel):
    payment_at: AwareDatetime
    amount: Decimal = Field(gt=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")


class RiskProvenance(BaseModel):
    """Evidence identifiers, never credentials. Verification is server side."""

    instrument_id: str
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    source: str = Field(min_length=1, max_length=256)
    source_version: str = Field(min_length=1, max_length=128)
    evidence_id: str = Field(min_length=1, max_length=256)
    observed_at: AwareDatetime
    available_at: AwareDatetime
    retrieved_at: AwareDatetime
    valid_until: AwareDatetime
    is_test_fixture: bool = False


class RiskParameterSnapshot(BaseModel):
    position_id: str | int
    portfolio_version: int | None = Field(default=None, ge=1)
    valuation_as_of: datetime
    parameter_source: ParameterSource
    parameter_version: str = Field(min_length=1, max_length=128)
    data_quality: DataQuality
    market_value: Decimal | None = Field(default=None, gt=0)
    modified_duration: Decimal | None = Field(default=None, gt=0)
    convexity: Decimal | None = Field(default=None, ge=0)
    cashflows: list[CashFlow] = Field(default_factory=list, max_length=2000)
    cashflows_complete: bool = False
    provenance: RiskProvenance | None = None
    spread_duration: Decimal | None = Field(default=None, gt=0)
    contract_price: Decimal | None = Field(default=None, gt=0)
    contract_multiplier: Decimal | None = Field(default=None, gt=0)
    margin_rate: Decimal | None = Field(default=None, ge=0, le=1)
    per_contract_dv01: Decimal | None = Field(default=None, gt=0)
    contract_face_value: Decimal | None = Field(default=None, gt=0)
    ctd_instrument_id: str | None = None
    ctd_face_value: Decimal | None = Field(default=None, gt=0)
    ctd_market_value: Decimal | None = Field(default=None, gt=0)
    conversion_factor: Decimal | None = Field(default=None, gt=0)
    fx_spot: Decimal | None = Field(default=None, gt=0)
    fx_pair: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class CoverageResult(BaseModel):
    numerator: Decimal | None
    denominator: Decimal | None
    basis: str
    covered_instrument_count: int = Field(ge=0)
    total_instrument_count: int = Field(ge=0)
    missing_reasons: list[str] = Field(default_factory=list)


class ResearchRiskResult(BaseModel):
    usage: Literal["research_only"] = "research_only"
    formal_eligible: Literal[False] = False
    test_only: bool = False
    portfolio_id: str | None
    portfolio_version: int
    position_id: str | int | None
    asset_scope: AssetScope
    instrument_id: str | None
    risk_type: RiskType
    risk_factor: RiskFactor
    risk_direction: str
    value: Decimal | None
    unit: str
    original_currency: str
    market: str
    data_as_of: datetime | None
    parameter_source: ParameterSource | None
    parameter_version: str | None
    calculation_method: str
    calculation_version: str
    result_state: ResultState
    data_quality: DataQuality
    coverage: CoverageResult | None = None
    missing_reason: str | None = None
    assumptions: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class RiskCalculationResponse(BaseModel):
    usage: Literal["research_only"] = "research_only"
    formal_eligible: Literal[False] = False
    test_only: bool = False
    parameter_digest: str = ""
    portfolio_id: str | None
    portfolio_version: int
    valuation_as_of: datetime
    calculation_version: str
    results: list[ResearchRiskResult]
    summaries: list[ResearchRiskResult]
    limitations: list[str] = Field(default_factory=list)


class ShockUnit(StrEnum):
    BASIS_POINT = "bp"
    PERCENT = "percent"


class ScenarioShock(BaseModel):
    risk_factor: RiskFactor
    shock_value: Decimal
    shock_unit: ShockUnit
    asset_scope: AssetScope | None = None

    @model_validator(mode="after")
    def validate_unit(self):
        rate_factors = {
            RiskFactor.CNY_GOVERNMENT_YIELD,
            RiskFactor.CNY_CREDIT_BENCHMARK_YIELD,
            RiskFactor.CNY_CREDIT_SPREAD,
            RiskFactor.CFFEX_FUTURES_YIELD,
            RiskFactor.CFFEX_BASIS,
            RiskFactor.USD_TREASURY_YIELD,
        }
        expected = ShockUnit.BASIS_POINT if self.risk_factor in rate_factors else ShockUnit.PERCENT
        if self.shock_unit != expected:
            raise ValueError(f"{self.risk_factor} requires shock_unit={expected}")
        return self


class ScenarioType(StrEnum):
    PREDEFINED = "predefined"
    USER_DEFINED = "user_defined"
    HISTORICAL = "historical"
    AI_CANDIDATE = "ai_candidate"


class ScenarioValidationState(StrEnum):
    CONFIRMED = "confirmed"
    RULE_VALIDATED = "rule_validated"
    CANDIDATE = "candidate"


class ScenarioDefinition(BaseModel):
    id: str | None = None
    scenario_type: ScenarioType
    name: str = Field(min_length=1, max_length=128)
    version: int = Field(default=1, ge=1)
    shocks: list[ScenarioShock] = Field(min_length=1, max_length=100)
    parameter_source: ParameterSource
    validation_state: ScenarioValidationState
    effective_from: date

    @model_validator(mode="after")
    def validate_definition(self):
        keys = [(shock.asset_scope, shock.risk_factor) for shock in self.shocks]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate shocks for the same asset and risk factor")
        if self.scenario_type == ScenarioType.AI_CANDIDATE:
            if self.validation_state != ScenarioValidationState.CANDIDATE:
                raise ValueError("AI scenarios must remain candidates until copied and confirmed")
        elif self.validation_state == ScenarioValidationState.CANDIDATE:
            raise ValueError("executable scenarios must be confirmed or rule_validated")

        factors = {shock.risk_factor for shock in self.shocks}
        if {
            RiskFactor.CFFEX_FUTURES_PRICE,
            RiskFactor.CFFEX_FUTURES_YIELD,
        }.issubset(factors):
            raise ValueError(
                "futures price and implied-yield shocks need an explicit mapping and cannot be combined"
            )
        return self


class ScenarioResult(BaseModel):
    position_id: str | int | None
    asset_scope: AssetScope
    risk_factor: RiskFactor
    shock_value: Decimal
    shock_unit: ShockUnit
    calculation_method: str
    estimated_pnl: Decimal | None
    currency: str
    result_state: ResultState
    coverage: CoverageResult | None = None
    missing_reason: str | None = None
    limitations: list[str] = Field(default_factory=list)


class ScenarioRunResponse(BaseModel):
    portfolio_id: str | None
    portfolio_version: int
    scenario_id: str | None
    scenario_version: int
    valuation_as_of: datetime
    calculation_version: str
    status: ResultState
    results: list[ScenarioResult]
    totals_by_currency: dict[str, Decimal]
    limitations: list[str] = Field(default_factory=list)
