from contextlib import contextmanager
from decimal import Decimal
from unittest.mock import MagicMock

import pytest

from backend.repositories.strategy_research_repository import StrategyResearchRepository
from backend.strategy.p7_contracts import ExecutionClass
from backend.strategy.p7_evidence import assess_execution, evidence_digest
from backend.strategy.p7_sandbox import input_digest, review_signal_code, run_signal_experiment
from backend.strategy.p7_service import content_hash, get_capability
from tests.strategy_fixtures import development_strategy_case


def run(code=None, **changes):
    requirement, generated, request = development_strategy_case()
    request = request.model_copy(update=changes)
    code = code or generated
    digest = content_hash(requirement, "development_test-intel-v1", code)
    stages, evidence = run_signal_experiment(code, digest, request)
    assessment = assess_execution(
        get_capability(requirement.instrument_code),
        ExecutionClass.EXPERIMENTAL,
        evidence,
        stages=stages,
        verified_receipts=frozenset({evidence_digest(evidence)}),
    )
    return stages, evidence, assessment


def test_generation_review_sandbox_experiment_and_formal_are_independent():
    stages, evidence, assessment = run()
    assert stages.generation == "succeeded" and stages.code_review == "passed"
    assert stages.sandbox == "succeeded"
    assert assessment.experimental_status == "passed" and assessment.formal_status == "blocked"
    assert assessment.formal_result is False and assessment.usage == "development_test"
    assert evidence.trade_count == 2
    assert evidence.realized_pnl == -40106 and evidence.ending_equity == 959894
    assert evidence.fees == 6 and evidence.slippage_cost == 100
    assert (
        assessment.performance_state == "loss_making" and assessment.technical_status == "succeeded"
    )
    assert all(t.filled_at > t.signal_at for t in evidence.transactions)


@pytest.mark.parametrize(
    "body",
    [
        "import os\ndef strategy(bar): buy(1)",
        "def strategy(bar):\n    buy(1)\n    open('secret')",
        "def strategy(bar):\n    buy(1)\n    eval('1')",
        "def strategy(bar):\n    buy(1)\n    x = bar.__class__",
        "def strategy(bar):\n    while True: buy(1)",
        "def strategy(bar):\n    buy(1)\n    x = bar['secret']",
        "@buy(1)\ndef strategy(bar): buy(1)",
        "def strategy(bar=buy(1)): buy(1)",
        "def strategy(bar):\n    bar = 1\n    buy(1)",
    ],
)
def test_unsupported_python_is_rejected_before_execution(body):
    stages, evidence, assessment = run(body)
    assert stages.generation == "succeeded" and stages.code_review == "rejected"
    assert stages.sandbox == "not_started" and evidence.trade_count == 0
    assert assessment.experimental_status == "blocked" and not assessment.formal_result


def test_runtime_error_and_real_fuel_exhaustion_do_not_become_experimental_passes():
    stages, evidence, assessment = run("def strategy(bar): buy(1 / 0)")
    assert stages.code_review == "passed" and stages.sandbox == "failed"
    assert assessment.experimental_status == "failed" and assessment.formal_status == "blocked"
    stages, evidence, assessment = run(max_steps=1)
    assert stages.sandbox == "timed_out"
    assert assessment.technical_status == "failed" and assessment.experimental_status == "failed"
    assert evidence.transactions == []


def test_no_signal_and_rule_rejection_remain_distinct():
    _, evidence, assessment = run(
        "def strategy(bar):\n    if bar['close'] > 999999:\n        buy(1)"
    )
    assert evidence.zero_trade_reason.value == "no_signal"
    assert assessment.experimental_status == "passed" and not assessment.formal_result
    _, evidence, assessment = run("def strategy(bar): buy(10)")
    assert evidence.zero_trade_reason.value == "order_rule_violation"
    assert assessment.experimental_status == "blocked"


def test_signal_short_circuit_never_executes_a_skipped_error():
    stages, _, assessment = run("def strategy(bar):\n    if False and 1 / 0:\n        buy(1)")
    assert stages.sandbox == "succeeded" and assessment.experimental_status == "passed"


def test_wall_deadline_has_an_independent_stop():
    _, code, request = development_strategy_case()
    clock = MagicMock(side_effect=[0, 100])
    stages, evidence = run_signal_experiment(code, "a" * 64, request, clock=clock)
    assert stages.sandbox == "timed_out" and evidence.trade_count == 0


@pytest.mark.parametrize(
    "field,value,reason",
    [
        ("fees", 0, "fee_total_mismatch"),
        ("slippage_cost", 0, "slippage_total_mismatch"),
        ("ending_equity", 1, "ending_equity_mismatch"),
        ("accounting_model_version", None, "missing_cost_fill_settlement_accounting_versions"),
        ("daily_settlements", [], "insufficient_equity_or_settlement_observations"),
    ],
)
def test_ledger_mismatches_cannot_be_laundered_into_a_pass(field, value, reason):
    stages, evidence, _ = run()
    evidence = evidence.model_copy(update={field: value})
    result = assess_execution(
        get_capability(evidence.instrument_code),
        ExecutionClass.EXPERIMENTAL,
        evidence,
        stages=stages,
        verified_receipts=frozenset({evidence_digest(evidence)}),
    )
    assert result.experimental_status == "blocked" and result.formal_status == "blocked"
    assert reason in result.reasons


def test_http_equivalent_self_assertion_has_no_execution_receipt():
    _, evidence, _ = run()
    result = assess_execution(
        get_capability(evidence.instrument_code), ExecutionClass.FORMAL, evidence
    )
    assert result.experimental_status == "blocked" and result.formal_result is False
    assert "missing_verified_sandbox_execution" in result.reasons
    assert all(
        "missing_trading_evidence:" + key in result.reasons
        for key in ("prices", "rolls", "fills", "costs", "slippage", "margin", "settlement")
    )


def test_development_test_stays_blocked_even_with_injected_receipts_and_capability():
    stages, evidence, _ = run()
    capability = get_capability(evidence.instrument_code)
    capability.formal_backtest_enabled = True
    capability.state = "formal_research_backtest"
    digest = evidence_digest(evidence)
    result = assess_execution(
        capability,
        ExecutionClass.FORMAL,
        evidence,
        stages=stages,
        verified_receipts=frozenset({digest}),
        verified_formal_receipts=frozenset({digest}),
    )
    assert result.experimental_status == "passed" and not result.formal_result
    assert "development_test_is_never_formal" in result.reasons


def test_input_digest_binds_snapshot_code_resource_limits_but_not_client_label():
    _, code, request = development_strategy_case()
    first = input_digest(code, request)
    assert first == input_digest(code, request.model_copy(update={"idempotency_key": "other-key"}))
    assert first != input_digest(code, request.model_copy(update={"max_steps": 10}))
    changed = request.model_copy(deep=True)
    changed.snapshot.fee_per_contract = Decimal("4")
    assert first != input_digest(code, changed)
    assert review_signal_code("self.Buy('T2703', 1)")[0] is None


def test_development_fixture_rejected_by_actual_session_target_before_insert(monkeypatch):
    repo, cursor, conn = StrategyResearchRepository(), MagicMock(), MagicMock()
    cursor.fetchone.return_value = {"database_name": "Sentiment_analysis"}
    conn.cursor.return_value.__enter__.return_value = cursor

    @contextmanager
    def connection():
        yield conn

    monkeypatch.setattr(repo, "_connection", connection)
    with pytest.raises(ValueError, match="_test"):
        repo.create_requirement("development_test", development_strategy_case()[0])
    assert [call.args[0] for call in cursor.execute.call_args_list] == [
        "SELECT DATABASE() AS database_name"
    ]
