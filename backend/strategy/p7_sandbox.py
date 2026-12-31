"""在测试环境用受限表达式计算交易信号，按下一条期货报价模拟成交。

只解释允许的语法节点，拒绝导入、属性访问、循环、文件操作和动态函数调用。"""

from __future__ import annotations

import ast
import hashlib
import json
import time
from decimal import Decimal, DecimalException
from typing import Callable, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from backend.strategy.p7_contracts import BacktestEvidence, StrategyStages
from backend.strategy.strategy_code_review import review_generated_code

PROFILE = "p7-signal-dsl-v1"


class DevelopmentQuote(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observed_at: AwareDatetime
    available_at: AwareDatetime
    price: Decimal = Field(gt=0, le=1000000)


class DevelopmentSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    usage: Literal["development_test"]
    source: str = Field(min_length=1, max_length=128)
    source_version: str = Field(min_length=1, max_length=128)
    instrument_code: str = Field(min_length=1, max_length=64)
    execution_instrument: str = Field(pattern=r"^(TS|TF|T|TL)\d{4}$")
    validation_cutoff_at: AwareDatetime
    retrieved_at: AwareDatetime
    quotes: list[DevelopmentQuote] = Field(min_length=2, max_length=512)
    initial_capital: Decimal = Field(gt=0, le=1000000000)
    multiplier: Decimal = Field(gt=0, le=1000000)
    fee_per_contract: Decimal = Field(ge=0, le=1000000)
    slippage_price: Decimal = Field(ge=0, le=1000)
    margin_rate: Decimal = Field(gt=0, le=1)
    max_position: int = Field(default=1, ge=1, le=10)
    allowed_direction: Literal["long", "short", "long_short"] = "long_short"

    @model_validator(mode="after")
    def chronological(self):
        """检查行情序列严格按时间排列，所有观测都必须在冻结的截止时点前可见。"""
        previous = None
        for quote in self.quotes:
            if not (
                quote.observed_at
                <= quote.available_at
                <= self.retrieved_at
                <= self.validation_cutoff_at
            ):
                raise ValueError("quote not observable at the frozen cutoff")
            if previous and (quote.observed_at <= previous.available_at):
                raise ValueError("next quote must follow previous signal availability")
            if quote.price <= self.slippage_price:
                raise ValueError("slippage must not make the fill price nonpositive")
            previous = quote
        return self


class DevelopmentRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    snapshot: DevelopmentSnapshot
    idempotency_key: str = Field(min_length=8, max_length=128)
    timeout_seconds: int = Field(default=2, ge=1, le=10)
    max_steps: int = Field(default=20000, ge=1, le=50000)


def input_digest(code_hash: str, request: DevelopmentRunRequest) -> str:
    payload = request.model_dump(mode="json", exclude={"idempotency_key"})
    return hashlib.sha256(
        json.dumps(
            {"code": code_hash, "profile": PROFILE, "input": payload}, sort_keys=True
        ).encode()
    ).hexdigest()


def generate_threshold_strategy(upper: Decimal, lower: Decimal) -> str:
    if not (Decimal("0") < lower < upper <= Decimal("1000000")):
        raise ValueError("thresholds must satisfy 0 < lower < upper <= 1000000")
    return (
        f"def strategy(bar):\n    if bar['close'] > {upper}:\n        buy(1)\n"
        f"    elif bar['close'] < {lower}:\n        sell(1)\n"
    )


_ALLOWED = {
    ast.Module,
    ast.FunctionDef,
    ast.arguments,
    ast.arg,
    ast.If,
    ast.Expr,
    ast.Call,
    ast.Name,
    ast.Load,
    ast.Store,
    ast.Constant,
    ast.Subscript,
    ast.Compare,
    ast.Gt,
    ast.Lt,
    ast.GtE,
    ast.LtE,
    ast.Eq,
    ast.NotEq,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.UnaryOp,
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.Return,
    ast.Assign,
    ast.Pass,
}


def review_signal_code(code: str) -> tuple[ast.FunctionDef | None, str | None]:
    """对信号代码进行静态检查，限制长度和语法节点，只接受解释器能处理的表达式。"""
    if len(code.encode()) > 20000:
        return None, "code_size_limit"
    try:
        legacy = review_generated_code(code)
        if not legacy.ok:
            return None, "code_review_rejected"
        tree = ast.parse(code)
        nodes = list(ast.walk(tree))
        if len(nodes) > 1000 or any(type(n) not in _ALLOWED for n in nodes):
            return None, "unsupported_signal_language_construct"
        if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
            return None, "one_strategy_function_required"
        function = tree.body[0]
        if (
            function.name != "strategy"
            or function.decorator_list
            or function.returns
            or ast.dump(function.args)
            != ast.dump(ast.parse("def strategy(bar): pass").body[0].args)
        ):
            return None, "invalid_strategy_signature"
        for node in nodes:
            if isinstance(node, ast.FunctionDef) and node is not function:
                return None, "nested_function_denied"
            if isinstance(node, ast.Name) and node.id.startswith("_"):
                return None, "private_names_denied"
            if isinstance(node, ast.Call) and not (
                isinstance(node.func, ast.Name)
                and node.func.id in {"buy", "sell"}
                and len(node.args) == 1
                and not node.keywords
            ):
                return None, "dynamic_or_external_call_denied"
            if isinstance(node, ast.Subscript) and not (
                isinstance(node.value, ast.Name)
                and node.value.id == "bar"
                and isinstance(node.slice, ast.Constant)
                and node.slice.value == "close"
            ):
                return None, "only_bar_close_is_readable"
            if isinstance(node, ast.Constant) and not (
                type(node.value) in {int, float, bool, type(None)} or node.value == "close"
            ):
                return None, "unsupported_literal"
            if isinstance(node, ast.Assign) and not (
                len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id not in {"bar", "buy", "sell"}
            ):
                return None, "invalid_assignment"
        return function, None
    except (SyntaxError, ValueError, RecursionError):
        return None, "invalid_signal_code"


class _FuelExhausted(Exception):
    """解释器已用尽本次策略允许的执行步数。"""


class _Return(Exception):
    """结束当前策略函数的执行，并退出嵌套的条件和循环。"""


class _Interpreter:
    def __init__(self, steps: int, deadline: float, clock: Callable[[], float]):
        self.remaining, self.deadline, self.clock = steps, deadline, clock
        self.env: dict[str, Decimal | bool | None] = {}
        self.price = Decimal(0)
        self.intents: list[int] = []

    def evaluate(self, node):
        """按允许的语法逐节点求值，每步扣减剩余操作数并检查执行时间。"""
        self.remaining -= 1
        if self.remaining < 0 or self.clock() >= self.deadline:
            raise _FuelExhausted
        if isinstance(node, ast.Constant):
            value = (
                node.value
                if node.value is None or type(node.value) is bool
                else Decimal(str(node.value))
            )
        elif isinstance(node, ast.Subscript):
            value = self.price
        elif isinstance(node, ast.Name):
            value = self.env[node.id]
        elif isinstance(node, ast.BinOp):
            left, right = self.evaluate(node.left), self.evaluate(node.right)
            if not isinstance(left, Decimal) or not isinstance(right, Decimal):
                raise ValueError("numeric_operands_required")
            if isinstance(node.op, ast.Add):
                value = left + right
            elif isinstance(node.op, ast.Sub):
                value = left - right
            elif isinstance(node.op, ast.Mult):
                value = left * right
            else:
                value = left / right
        elif isinstance(node, ast.Compare):
            left, value = self.evaluate(node.left), True
            for op, comparator in zip(node.ops, node.comparators):
                right = self.evaluate(comparator)
                value = (
                    value
                    and {
                        ast.Gt: lambda: left > right,
                        ast.Lt: lambda: left < right,
                        ast.GtE: lambda: left >= right,
                        ast.LtE: lambda: left <= right,
                        ast.Eq: lambda: left == right,
                        ast.NotEq: lambda: left != right,
                    }[type(op)]()
                )
                left = right
        elif isinstance(node, ast.UnaryOp):
            operand = self.evaluate(node.operand)
            value = (
                not operand
                if isinstance(node.op, ast.Not)
                else -operand
                if isinstance(node.op, ast.USub)
                else +operand
            )
        elif isinstance(node, ast.BoolOp):
            value = isinstance(node.op, ast.And)
            for item in node.values:
                value = bool(self.evaluate(item))
                if value != isinstance(node.op, ast.And):
                    break
        elif isinstance(node, ast.Call):
            quantity = self.evaluate(node.args[0])
            if (
                not isinstance(quantity, Decimal)
                or quantity != int(quantity)
                or not 1 <= quantity <= 10
            ):
                raise ValueError("invalid_order_quantity")
            if len(self.intents) >= 2:
                raise ValueError("order_limit_per_quote")
            self.intents.append(int(quantity) * (1 if node.func.id == "buy" else -1))
            value = None
        else:
            raise ValueError("unsupported_expression")
        if isinstance(value, Decimal) and (not value.is_finite() or abs(value) > Decimal("1e12")):
            raise ValueError("numeric_limit")
        return value

    def block(self, nodes):
        """逐条执行已检查的赋值或条件分支，与表达式求值共用同一份执行额度。"""
        for node in nodes:
            self.remaining -= 1
            if self.remaining < 0 or self.clock() >= self.deadline:
                raise _FuelExhausted
            if isinstance(node, ast.If):
                self.block(node.body if self.evaluate(node.test) else node.orelse)
            elif isinstance(node, ast.Assign):
                self.env[node.targets[0].id] = self.evaluate(node.value)
            elif isinstance(node, ast.Expr):
                self.evaluate(node.value)
            elif isinstance(node, ast.Return):
                if node.value:
                    self.evaluate(node.value)
                raise _Return


def run_signal_experiment(
    code: str,
    code_hash: str,
    request: DevelopmentRunRequest,
    *,
    clock: Callable[[], float] = time.monotonic,
) -> tuple[StrategyStages, BacktestEvidence]:
    """串联代码检查、信号计算和模拟成交，记录失败所处阶段及可重现的输入。"""
    stages = StrategyStages(generation="succeeded" if code.strip() else "failed")
    snapshot = request.snapshot
    fingerprint = input_digest(code_hash, request)
    common = dict(
        usage="development_test",
        instrument_code=snapshot.instrument_code,
        strategy_content_hash=code_hash,
        execution_fingerprint=fingerprint,
        execution_input=request.model_dump(mode="json", exclude={"idempotency_key"}),
        data_snapshot_version=snapshot.source_version,
        backtest_started_at=snapshot.quotes[0].available_at,
        backtest_ended_at=snapshot.quotes[-1].available_at,
        initial_capital=float(snapshot.initial_capital),
        capital_currency="CNY",
        external_service_version=PROFILE,
        external_task_id=fingerprint,
        raw_log_reference="development_test://execution/" + fingerprint,
        limitations=[
            "development_test",
            "synthetic_parameters_not_production",
            "restricted_signal_language_not_arbitrary_python",
            "hypothetical_next_quote_fills_not_real_transactions",
        ],
    )
    function, error = review_signal_code(code)
    stages.code_review = "rejected" if error else "passed"
    if error:
        return stages, BacktestEvidence(
            **common,
            trade_count=0,
            order_count=0,
            zero_trade_reason="code_failure",
            evidence_references=[error],
        )
    interpreter = _Interpreter(request.max_steps, clock() + request.timeout_seconds, clock)
    signals = []
    try:
        for quote in snapshot.quotes:
            interpreter.env, interpreter.price, interpreter.intents = {}, quote.price, []
            try:
                interpreter.block(function.body)
            except _Return:
                pass
            signals.append(list(interpreter.intents))
    except _FuelExhausted:
        stages.sandbox = "timed_out"
        return stages, BacktestEvidence(
            **common,
            trade_count=0,
            order_count=0,
            zero_trade_reason="code_failure",
            evidence_references=["sandbox_resource_or_time_limit"],
        )
    except (ValueError, KeyError, TypeError, DecimalException, OverflowError):
        stages.sandbox = "failed"
        return stages, BacktestEvidence(
            **common,
            trade_count=0,
            order_count=0,
            zero_trade_reason="code_failure",
            evidence_references=["sandbox_runtime_error"],
        )
    stages.sandbox = "succeeded"
    return stages, _backtest(snapshot, signals, common)


def _backtest(snapshot, signals, common):
    """用下一条可用报价撮合上一时点的信号，按持仓和资金限制生成成交记录与净值。"""
    cash, position, previous = snapshot.initial_capital, 0, snapshot.quotes[0].price
    orders, trades, settlements, equity, positions = [], [], [], [], []
    fees = slippage = Decimal(0)
    pending = []
    for index, quote in enumerate(snapshot.quotes):
        before = cash
        variation = position * (quote.price - previous) * snapshot.multiplier
        cash += variation
        for order in pending:
            amount = order["signed_quantity"]
            next_position = position + amount
            fee = abs(amount) * snapshot.fee_per_contract
            slip = abs(amount) * snapshot.slippage_price * snapshot.multiplier
            margin = abs(next_position) * quote.price * snapshot.multiplier * snapshot.margin_rate
            if (
                snapshot.allowed_direction == "long"
                and next_position < 0
                or snapshot.allowed_direction == "short"
                and next_position > 0
            ):
                order["status"] = "direction_rejected"
            elif abs(next_position) > snapshot.max_position:
                order["status"] = "position_limit_rejected"
            elif cash - fee - slip < margin:
                order["status"] = "margin_insufficient"
            else:
                order["status"] = "filled"
                fill = quote.price + (
                    snapshot.slippage_price if amount > 0 else -snapshot.slippage_price
                )
                cash -= fee + slip
                fees, slippage = fees + fee, slippage + slip
                trades.append(
                    dict(
                        order_id=order["order_id"],
                        instrument_code=snapshot.execution_instrument,
                        signal_at=order["signal_at"],
                        filled_at=quote.available_at,
                        side="buy" if amount > 0 else "sell",
                        quantity=abs(amount),
                        price=float(fill),
                        currency="CNY",
                        fee=float(fee),
                        slippage_cost=float(slip),
                        price_source="development_test:" + snapshot.source,
                        fill_model_version="development-next-observable-quote-v1",
                    )
                )
                position = next_position
        settlements.append(
            dict(
                settled_at=quote.available_at,
                currency="CNY",
                cash_before=float(before),
                cash_after=float(cash),
                realized_pnl=float(cash - before),
                variation_margin=float(variation),
                settlement_model_version="development-daily-futures-v1",
            )
        )
        margin = abs(position) * quote.price * snapshot.multiplier * snapshot.margin_rate
        equity.append(
            dict(
                observed_at=quote.available_at,
                currency="CNY",
                equity=float(cash),
                cash=float(cash),
                market_value=0,
                margin_used=float(margin),
            )
        )
        positions.append(
            dict(
                observed_at=quote.available_at.isoformat(),
                quantity=position,
                instrument_code=snapshot.execution_instrument,
                usage="development_test",
            )
        )
        pending = []
        for amount in signals[index]:
            order = dict(
                order_id=f"development-{len(orders) + 1}",
                signed_quantity=amount,
                signal_at=quote.available_at,
                instrument_code=snapshot.execution_instrument,
                status="unfilled_end_of_data",
            )
            orders.append(order)
            pending.append(order)
        previous = quote.price
    # 订单流水会保存为 JSON，时间统一写成 ISO 字符串。
    for order in orders:
        order["signal_at"] = order["signal_at"].isoformat()
    return BacktestEvidence(
        **common,
        cost_model_version="development-fixed-fee-v1",
        fill_model_version="development-next-observable-quote-v1",
        settlement_model_version="development-daily-futures-v1",
        accounting_model_version="development-settled-futures-cash-v1",
        trade_count=len(trades),
        order_count=len(orders),
        orders=orders,
        transactions=trades,
        daily_settlements=settlements,
        equity_curve=equity,
        positions=positions,
        fees=float(fees),
        slippage_cost=float(slippage),
        realized_pnl=float(cash - snapshot.initial_capital),
        ending_equity=float(cash),
        zero_trade_reason=(
            None
            if trades
            else "margin_insufficient"
            if any(o["status"] == "margin_insufficient" for o in orders)
            else "order_rule_violation"
            if any(o["status"] in {"position_limit_rejected", "direction_rejected"} for o in orders)
            else "no_signal"
            if not orders
            else "data_insufficient"
        ),
    )
