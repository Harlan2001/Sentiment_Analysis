"""Scoped development_test P7 execution and evidence integration tests."""

import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.repositories import strategy_execution_repository as executor_module
from backend.repositories.strategy_execution_repository import StrategyExecutionRepository
from backend.repositories.strategy_research_repository import StrategyResearchRepository
from backend.strategy.p7_contracts import BacktestEvidence, StrategyRequirement
from backend.strategy.p7_service import assess_backtest, content_hash, get_capability
from tests.strategy_fixtures import development_strategy_case

pytestmark = pytest.mark.integration


@pytest.fixture
def p7_case(mysql_conn, test_db_name, request):
    with mysql_conn.cursor() as cursor:
        cursor.execute("SELECT DATABASE()")
        assert cursor.fetchone()[0] == test_db_name and test_db_name.endswith("_test")
    owner = "development_test-t12-" + uuid4().hex

    def cleanup():
        with mysql_conn.cursor() as cursor:
            cursor.execute(
                "DELETE FROM research_strategy_requirements WHERE owner_username=%s", (owner,)
            )
        mysql_conn.commit()

    request.addfinalizer(cleanup)
    repo, executor = StrategyResearchRepository(), StrategyExecutionRepository()
    requirement, code, execution = development_strategy_case()
    saved = repo.create_requirement(owner, requirement)
    package = repo.save_intelligence_package(
        owner,
        saved["id"],
        {
            "usage": "development_test",
            "package_version": "development_test-intel-v1",
            "data_cutoff": execution.snapshot.validation_cutoff_at.isoformat(),
            "instrument_code": requirement.instrument_code,
            "facts": [],
        },
    )

    def version_for(code=code):
        return repo.create_version(
            owner,
            saved["id"],
            package_version=package["package_version"],
            content_hash=content_hash(requirement, package["package_version"], code),
            code=code,
            code_review_state="passed",
            code_review_details=["development_test"],
            confirmed=True,
        )

    return SimpleNamespace(
        owner=owner,
        repo=repo,
        executor=executor,
        request=execution,
        version_for=version_for,
        conn=mysql_conn,
        requirement=saved,
    )


def test_generation_version_execution_ledger_and_owner_scoping(p7_case):
    f = p7_case
    version = f.version_for()
    assert f.version_for()["id"] == version["id"]
    assert len(f.repo.list_versions(f.owner, f.requirement["id"])) == 1
    result = f.executor.run_development(f.owner, version["id"], f.request)
    assessment = result["result"]["assessment_json"]
    assert assessment["stages"] == {
        "generation": "succeeded",
        "code_review": "passed",
        "sandbox": "succeeded",
        "experimental_backtest": "passed",
        "formal_backtest": "blocked",
    }
    evidence = result["result"]["evidence_json"]
    assert evidence["usage"] == "development_test" and evidence["trade_count"] == 2
    assert evidence["execution_input"]["snapshot"]["usage"] == "development_test"
    stored = f.repo.get_result(f.owner, result["attempt"]["id"])
    assert stored["formal_result"] == 0
    assert stored["assessment_json"] == assessment
    assert stored["evidence_json"] == evidence
    assert f.repo.get_result("other-user", result["attempt"]["id"]) is None
    assert f.repo.get_version("other-user", version["id"]) is None
    with pytest.raises(LookupError):
        f.executor.run_development("other-user", version["id"], f.request)


def test_concurrent_idempotency_and_frozen_input_conflict(p7_case):
    f = p7_case
    version = f.version_for()
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: f.executor.run_development(f.owner, version["id"], f.request), range(2)
            )
        )
    assert results[0]["attempt"]["id"] == results[1]["attempt"]["id"]
    assert sum(not r["replayed"] for r in results) == 1
    assert len(f.repo.list_attempts(f.owner, version["id"])) == 1
    changed = f.request.model_copy(update={"max_steps": 1})
    with pytest.raises(ValueError, match="idempotency_key_conflict"):
        f.executor.run_development(f.owner, version["id"], changed)


@pytest.mark.parametrize(
    "code,steps,status",
    [
        ("def strategy(bar): buy(1 / 0)", 20000, "failed"),
        (None, 1, "timed_out"),
        ("import os\ndef strategy(bar): buy(1)", 20000, "rejected"),
    ],
)
def test_terminal_failure_timeout_and_rejection_are_persisted_and_replayable(
    p7_case, code, steps, status
):
    f = p7_case
    version = f.version_for(code) if code else f.version_for()
    request = f.request.model_copy(update={"max_steps": steps})
    first = f.executor.run_development(f.owner, version["id"], request)
    assert first["attempt"]["status"] == status
    assert first["result"]["assessment_json"]["formal_status"] == "blocked"
    assert first["result"]["assessment_json"]["experimental_status"] != "passed"
    second = f.executor.run_development(f.owner, version["id"], request)
    assert second["replayed"] and second["attempt"]["id"] == first["attempt"]["id"]


def test_unexpected_executor_error_rolls_back_and_retry_recovers(p7_case, monkeypatch):
    f = p7_case
    version = f.version_for()
    original = executor_module.run_signal_experiment

    def crash(*args, **kwargs):
        raise RuntimeError("development_test injected executor crash")

    monkeypatch.setattr(executor_module, "run_signal_experiment", crash)
    with pytest.raises(RuntimeError, match="injected"):
        f.executor.run_development(f.owner, version["id"], f.request)
    assert f.repo.list_attempts(f.owner, version["id"]) == []
    monkeypatch.setattr(executor_module, "run_signal_experiment", original)
    assert (
        f.executor.run_development(f.owner, version["id"], f.request)["attempt"]["status"]
        == "succeeded"
    )


def test_direct_completion_cannot_promote_client_evidence_or_overwrite_result(p7_case):
    f = p7_case
    version = f.version_for()
    executed = f.executor.run_development(f.owner, version["id"], f.request)
    evidence = BacktestEvidence.model_validate(executed["result"]["evidence_json"])
    attempt = f.repo.create_attempt(
        f.owner,
        version["id"],
        {
            "execution_class": "experimental",
            "idempotency_key": "development_test-untrusted",
            "sandbox_profile": "p7-untrusted-python-v1",
            "network_policy": "deny_all",
            "timeout_seconds": 1,
            "memory_limit_mb": 64,
            "status": "queued",
        },
    )
    forged = assess_backtest(get_capability(evidence.instrument_code), "formal", evidence)
    forged.formal_result = True
    saved = f.repo.complete_attempt(f.owner, attempt["id"], evidence, forged)
    assert not saved["assessment"]["formal_result"]
    assert saved["assessment"]["experimental_status"] == "blocked"
    assert f.repo.complete_attempt(f.owner, attempt["id"], evidence, forged)["id"] == saved["id"]
    changed = evidence.model_copy(update={"ending_equity": 1})
    with pytest.raises(ValueError, match="completion_evidence_conflict"):
        f.repo.complete_attempt(f.owner, attempt["id"], changed, forged)


def test_package_and_draft_confirmation_replay_preserve_frozen_versions(p7_case):
    f = p7_case
    package = f.repo.get_intelligence_package(
        f.owner, f.requirement["id"], "development_test-intel-v1"
    )
    replay = f.repo.save_intelligence_package(f.owner, f.requirement["id"], package["package_json"])
    assert replay["id"] == package["id"]
    with pytest.raises(ValueError, match="package_version_conflict"):
        f.repo.save_intelligence_package(
            f.owner,
            f.requirement["id"],
            package["package_json"] | {"facts": ["development_test changed"]},
        )
    requirement = StrategyRequirement.model_validate(f.requirement["requirement_json"])
    code = "def strategy(bar): buy(1)"
    payload = dict(
        package_version=package["package_version"],
        code=code,
        content_hash=content_hash(requirement, package["package_version"], code),
        code_review_state="passed",
        code_review_details=["development_test"],
    )
    draft = f.repo.create_version(f.owner, f.requirement["id"], **payload, confirmed=False)
    confirmed = f.repo.create_version(f.owner, f.requirement["id"], **payload, confirmed=True)
    assert draft["id"] == confirmed["id"] and confirmed["business_version"] == 1
    assert confirmed["confirmed_at"] and confirmed["lifecycle_state"] == "confirmed"
    assert (
        f.repo.create_version(f.owner, f.requirement["id"], **payload, confirmed=False)[
            "lifecycle_state"
        ]
        == "confirmed"
    )


def test_legacy_read_does_not_upgrade_or_rewrite_historical_evidence(p7_case):
    f = p7_case
    result = f.executor.run_development(f.owner, f.version_for()["id"], f.request)
    legacy = {
        "formal_result": False,
        "usage": "development_test",
        "research_quality": "experimental",
    }
    with f.conn.cursor() as cursor:
        cursor.execute(
            "UPDATE research_formal_backtest_results SET assessment_json=%s WHERE id=%s AND owner_username=%s",
            (json.dumps(legacy), result["result"]["id"], f.owner),
        )
    loaded = f.repo.get_result(f.owner, result["attempt"]["id"])
    assert not loaded["formal_result"]
    assert loaded["assessment_json"]["formal_status"] == "blocked"
    assert loaded["assessment_json"]["experimental_status"] == "blocked"
    with f.conn.cursor() as cursor:
        cursor.execute(
            "SELECT assessment_json FROM research_formal_backtest_results WHERE id=%s",
            (result["result"]["id"],),
        )
        assert json.loads(cursor.fetchone()[0]) == legacy
