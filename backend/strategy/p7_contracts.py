"""P7 strategy-research contracts.

These contracts deliberately separate research availability, legacy DreamStrategy
compatibility and formal research-backtest eligibility.  A selectable symbol is
not evidence that it has trading-grade data or accounting support.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator


class CapabilityState(StrEnum):
    NOT_ENABLED = "not_enabled"
    CONFIGURED = "configured"
    BASIC_VALIDATED = "basic_validated"
    FORMAL_RESEARCH_BACKTEST = "formal_research_backtest"


class ExecutionClass(StrEnum):
    DIAGNOSTIC = "diagnostic"
    EXPERIMENTAL = "experimental"
    FORMAL = "formal"


class ZeroTradeReason(StrEnum):
    NO_SIGNAL = "no_signal"
    DATA_INSUFFICIENT = "data_insufficient"
    ORDER_REJECTED = "order_rejected"
    ORDER_RULE_VIOLATION = "order_rule_violation"
    CAPITAL_INSUFFICIENT = "capital_insufficient"
    MARGIN_INSUFFICIENT = "margin_insufficient"
    CODE_FAILURE = "code_failure"
    EXTERNAL_ERROR = "external_error"
    UNVERIFIABLE_RESULT = "unverifiable_result"
    INSTRUMENT_CAPABILITY = "instrument_capability"


FORMAL_EVIDENCE_KEYS = frozenset(
    {
        "trading_grade_prices",
        "historical_available_at",
        "instrument_mapping",
        "trading_rules",
        "cost_model",
        "fill_model",
        "settlement_model",
        "accounting_model",
        "external_service_run",
        "reproducible_result",
        "roll_schedule",
        "slippage_model",
        "margin_model",
        "transaction_ledger",
    }
)


class CapabilityEvidence(BaseModel):
    usage: Literal["research", "development_test"] = "research"
    key: str
    passed: bool
    source: str
    observed_at: datetime
    version: str
    note: str = ""


class StrategyInstrumentCapability(BaseModel):
    instrument_code: str
    label: str
    asset_scope: Literal[
        "china_government_bond",
        "credit_bond",
        "china_government_bond_futures",
        "us_treasury",
    ]
    instrument_kind: Literal[
        "research_indicator",
        "specific_bond",
        "specific_futures_contract",
        "continuous_series",
        "active_bond_alias",
        "approved_trading_tool",
    ]
    external_instrument_code: str | None = None
    alias_of: str | None = None
    market: str
    currency: str
    state: CapabilityState
    research_enabled: bool = True
    legacy_generation_enabled: bool = False
    formal_backtest_enabled: bool = False
    evidence: list[CapabilityEvidence] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    rejection_reasons: list[str] = Field(default_factory=list)
    capability_version: int = 1

    @model_validator(mode="after")
    def validate_formal_state(self) -> "StrategyInstrumentCapability":
        if self.formal_backtest_enabled or self.state == CapabilityState.FORMAL_RESEARCH_BACKTEST:
            passed = {item.key for item in self.evidence if item.passed}
            missing = sorted(FORMAL_EVIDENCE_KEYS - passed)
            if missing:
                raise ValueError(f"formal capability is missing evidence: {', '.join(missing)}")
            if self.instrument_kind in {"research_indicator", "continuous_series"}:
                raise ValueError(
                    "research indicators and continuous series cannot be formal execution instruments"
                )
        return self


class StrategyRequirement(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    usage: Literal["research", "development_test"] = "research"
    max_abs_contracts: int | None = Field(default=None, ge=1, le=10)
    name: str = Field(min_length=1, max_length=255)
    research_objective: str = Field(min_length=1, max_length=4000)
    instrument_code: str
    asset_scope: str
    direction: Literal["long", "short", "long_short", "hedge"]
    capital_amount: float = Field(gt=0)
    capital_currency: str = Field(min_length=3, max_length=3)
    start_date: str
    end_date: str
    signal_rules: list[str] = Field(min_length=1)
    position_rules: list[str] = Field(min_length=1)
    exit_rules: list[str] = Field(min_length=1)
    strategy_logic: list[str] = Field(default_factory=list)
    signal_sources: list[str] = Field(default_factory=list)
    trading_frequency: str | None = None
    position_sizing_rules: list[str] = Field(default_factory=list)
    risk_constraints: list[str] = Field(default_factory=list)
    settlement_rules: list[str] = Field(default_factory=list)
    research_basis: list[str] = Field(default_factory=list)
    cost_model_ref: str | None = None
    fill_model_ref: str | None = None
    settlement_model_ref: str | None = None
    user_assumptions: list[str] = Field(default_factory=list)


class IntelligenceReference(BaseModel):
    usage: Literal["research", "development_test"] = "research"
    reference_type: Literal[
        "market_data",
        "event_evidence",
        "factor_application",
        "historical_research",
        "qualified_forecast",
        "portfolio_risk",
        "user_assumption",
    ]
    reference_id: str
    version: str
    available_at: datetime | None = None
    quality_state: str
    eligible: bool
    summary: str = ""
    limitation: str | None = None


class StrategyIntelligencePackage(BaseModel):
    usage: Literal["research", "development_test"] = "research"
    instrument_code: str
    asset_scope: str
    research_objective: str
    data_cutoff: datetime
    facts: list[IntelligenceReference] = Field(default_factory=list)
    research_judgments: list[IntelligenceReference] = Field(default_factory=list)
    historical_statistics: list[IntelligenceReference] = Field(default_factory=list)
    forecasts: list[IntelligenceReference] = Field(default_factory=list)
    portfolio_constraints: list[IntelligenceReference] = Field(default_factory=list)
    user_assumptions: list[IntelligenceReference] = Field(default_factory=list)
    excluded_references: list[IntelligenceReference] = Field(default_factory=list)
    missing_information: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    token_budget: int = Field(default=6000, ge=500, le=30000)
    package_version: str


class StrategyVersionArtifact(BaseModel):
    requirement: StrategyRequirement
    intelligence_package_version: str
    code: str
    code_language: Literal["python"] = "python"
    code_review_state: Literal["passed", "rejected", "not_available_before_external_execution"]
    code_review_details: list[str] = Field(default_factory=list)
    business_version: int = Field(ge=1)
    content_hash: str
    confirmed_by: str | None = None
    confirmed_at: datetime | None = None
    lifecycle_state: Literal["draft", "confirmed", "retired"] = "draft"


class ExecutionAttempt(BaseModel):
    attempt_no: int = Field(ge=1)
    strategy_content_hash: str
    execution_class: ExecutionClass
    idempotency_key: str
    sandbox_profile: str
    network_policy: Literal["deny_all", "dream_only"]
    timeout_seconds: int = Field(ge=1, le=3600)
    memory_limit_mb: int = Field(ge=64, le=8192)
    status: Literal["queued", "running", "succeeded", "failed", "timed_out", "rejected"]
    failure_reason: str | None = None


class TransactionRecord(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    order_id: str
    instrument_code: str
    signal_at: datetime
    filled_at: datetime
    side: Literal["buy", "sell"]
    position_effect: Literal["open", "close", "none"] = "none"
    quantity: float = Field(gt=0)
    price: float = Field(gt=0)
    currency: str = Field(min_length=3, max_length=3)
    fee: float = Field(ge=0)
    slippage_cost: float = Field(ge=0)
    price_source: str
    fill_model_version: str

    @model_validator(mode="after")
    def validate_fill_time(self) -> "TransactionRecord":
        if self.filled_at < self.signal_at:
            raise ValueError("a transaction cannot fill before its signal")
        return self


class SettlementRecord(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    settled_at: datetime
    currency: str = Field(min_length=3, max_length=3)
    cash_before: float
    cash_after: float
    realized_pnl: float
    variation_margin: float | None = None
    coupon_cashflow: float | None = None
    principal_cashflow: float | None = None
    settlement_model_version: str


class EquityPoint(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    observed_at: datetime
    currency: str = Field(min_length=3, max_length=3)
    equity: float
    cash: float
    market_value: float
    margin_used: float | None = None


class BacktestEvidence(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    usage: Literal["research", "development_test"] = "research"
    strategy_content_hash: str | None = None
    execution_fingerprint: str | None = None
    execution_input: dict[str, Any] = Field(default_factory=dict)
    proofs: list[TradingEvidenceProof] = Field(default_factory=list)
    instrument_code: str
    backtest_started_at: datetime | None = None
    backtest_ended_at: datetime | None = None
    initial_capital: float | None = Field(default=None, gt=0)
    capital_currency: str | None = Field(default=None, min_length=3, max_length=3)
    data_snapshot_version: str
    cost_model_version: str | None = None
    fill_model_version: str | None = None
    settlement_model_version: str | None = None
    accounting_model_version: str | None = None
    external_service_version: str | None = None
    external_task_id: str | None = None
    trade_count: int = Field(ge=0)
    order_count: int = Field(ge=0)
    fees: float | None = None
    slippage_cost: float | None = None
    realized_pnl: float | None = None
    ending_equity: float | None = None
    zero_trade_reason: ZeroTradeReason | None = None
    orders: list[dict[str, Any]] = Field(default_factory=list)
    transactions: list[TransactionRecord] = Field(default_factory=list)
    daily_settlements: list[SettlementRecord] = Field(default_factory=list)
    equity_curve: list[EquityPoint] = Field(default_factory=list)
    positions: list[dict[str, Any]] = Field(default_factory=list)
    metric_methodology: dict[str, str] = Field(default_factory=dict)
    performance_metrics: dict[str, float | None] = Field(default_factory=dict)
    evidence_references: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    raw_log_reference: str | None = None

    @model_validator(mode="after")
    def validate_zero_trade(self) -> "BacktestEvidence":
        if self.trade_count == 0 and self.zero_trade_reason is None:
            raise ValueError("zero-trade results require an explicit reason")
        if self.trade_count > 0 and self.zero_trade_reason is not None:
            raise ValueError("a traded result cannot carry zero_trade_reason")
        if self.order_count < self.trade_count:
            raise ValueError("trade_count cannot exceed order_count")
        if self.trade_count != len(self.transactions):
            raise ValueError("trade_count must match the transaction ledger")
        return self


class BacktestAssessment(BaseModel):
    gate_version: Literal["p7-evidence-v2"] = "p7-evidence-v2"
    usage: Literal["research", "development_test"] = "research"
    stages: StrategyStages = Field(default_factory=lambda: StrategyStages())
    experimental_status: Literal["passed", "blocked", "failed"] = "blocked"
    formal_status: Literal["passed", "blocked"] = "blocked"
    technical_status: Literal["succeeded", "failed", "rejected"]
    research_quality: Literal["formal", "experimental", "insufficient_evidence"]
    performance_state: Literal["profitable", "loss_making", "flat", "not_assessable"]
    reproducible: bool
    formal_result: bool
    reasons: list[str]
    limitations: list[str]


class StrategyStages(BaseModel):
    generation: Literal["succeeded", "failed", "not_started"] = "not_started"
    code_review: Literal["passed", "rejected", "not_started"] = "not_started"
    sandbox: Literal["succeeded", "failed", "timed_out", "blocked", "not_started"] = "not_started"
    experimental_backtest: Literal["passed", "blocked", "failed"] = "blocked"
    formal_backtest: Literal["passed", "blocked"] = "blocked"


class TradingEvidenceProof(BaseModel):
    kind: Literal["prices", "rolls", "fills", "costs", "slippage", "margin", "settlement"]
    source: str = Field(min_length=1, max_length=256)
    source_version: str = Field(min_length=1, max_length=128)
    content_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    available_at: AwareDatetime
    retrieved_at: AwareDatetime
    records: int = Field(ge=0)


BacktestEvidence.model_rebuild()
BacktestAssessment.model_rebuild()
