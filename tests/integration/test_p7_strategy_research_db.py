"""P7 strategy version and execution-attempt persistence against the test database."""

from __future__ import annotations

import pytest

from backend.repositories.strategy_research_repository import StrategyResearchRepository
from backend.strategy.p7_contracts import BacktestEvidence, ExecutionClass, StrategyRequirement
from backend.strategy.p7_service import assess_backtest, get_capability

pytestmark = pytest.mark.integration

TABLES = (
    "research_formal_backtest_results",
    "research_strategy_execution_attempts",
    "research_strategy_versions",
    "research_strategy_intelligence_packages",
    "research_strategy_requirements",
)


@pytest.fixture(autouse=True)
def _clean(mysql_conn, clean_tables):
    with mysql_conn.cursor() as cursor:
        for table in TABLES:
            cursor.execute("SHOW TABLES LIKE %s", (table,))
            if not cursor.fetchone():
                pytest.skip(f"测试库尚未包含 {table}，请先由主流程执行 P7 DDL")
    clean_tables(*TABLES)


def requirement() -> StrategyRequirement:
    return StrategyRequirement(
        name="P7 integration fixture",
        research_objective="验证版本与执行尝试隔离",
        instrument_code="FCT_T_MAIN",
        asset_scope="china_government_bond_futures",
        direction="long_short",
        capital_amount=1_000_000,
        capital_currency="CNY",
        start_date="2025-01-01",
        end_date="2025-06-30",
        signal_rules=["fixture signal"],
        position_rules=["one contract"],
        exit_rules=["fixture exit"],
    )


def test_business_version_attempt_retry_result_and_owner_isolation():
    repository = StrategyResearchRepository()
    created = repository.create_requirement("alice", requirement())
    requirement_id = created["id"]
    package = repository.save_intelligence_package(
        "alice",
        requirement_id,
        {
            "package_version": "p7-intel-fixture-v1",
            "data_cutoff": "2025-01-01T00:00:00+00:00",
            "instrument_code": "FCT_T_MAIN",
            "facts": [],
        },
    )
    assert package["package_version"] == "p7-intel-fixture-v1"

    version = repository.create_version(
        "alice",
        requirement_id,
        package_version="p7-intel-fixture-v1",
        content_hash="a" * 64,
        code="self.Buy('FCT_T_MAIN', 1)",
        code_review_state="passed",
        code_review_details=[],
        confirmed=True,
    )
    assert version["business_version"] == 1
    assert version["lifecycle_state"] == "confirmed"

    attempt_payload = {
        "execution_class": "experimental",
        "idempotency_key": "p7-fixture-attempt-1",
        "sandbox_profile": "p7-untrusted-python-v1",
        "network_policy": "dream_only",
        "timeout_seconds": 900,
        "memory_limit_mb": 1024,
        "status": "queued",
        "failure_reason": None,
    }
    first_attempt = repository.create_attempt("alice", version["id"], attempt_payload)
    duplicate = repository.create_attempt("alice", version["id"], attempt_payload)
    assert duplicate["id"] == first_attempt["id"]
    assert repository.list_attempts("alice", version["id"])[0]["attempt_no"] == 1
    assert repository.list_versions("alice", requirement_id)[0]["business_version"] == 1

    evidence = BacktestEvidence(
        instrument_code="FCT_T_MAIN",
        data_snapshot_version="fixture-prices-v1",
        trade_count=0,
        order_count=0,
        zero_trade_reason="no_signal",
        raw_log_reference="fixture://log/1",
    )
    assessment = assess_backtest(
        get_capability("FCT_T_MAIN"), ExecutionClass.EXPERIMENTAL, evidence
    )
    result = repository.complete_attempt(
        "alice", first_attempt["id"], evidence, assessment
    )
    repeated = repository.complete_attempt(
        "alice", first_attempt["id"], evidence, assessment
    )
    assert repeated["id"] == result["id"]
    assert result["assessment"]["formal_result"] is False
    assert repository.get_result("alice", first_attempt["id"])["formal_result"] == 0

    assert repository.get_requirement("bob", requirement_id) is None
    assert repository.get_version("bob", version["id"]) is None
    assert repository.get_attempt("bob", first_attempt["id"]) is None
    assert repository.get_result("bob", first_attempt["id"]) is None
