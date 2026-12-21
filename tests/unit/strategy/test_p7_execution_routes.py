from unittest.mock import MagicMock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.routers import strategy_research as routes
from backend.strategy.p7_service import build_intelligence_package
from tests.strategy_fixtures import development_strategy_case


def app_client():
    app = FastAPI()
    app.include_router(routes.router)
    return TestClient(app)


def setup_repo(monkeypatch):
    requirement, code, request = development_strategy_case()
    repo = MagicMock()
    repo.get_requirement.return_value = {
        "instrument_code": requirement.instrument_code,
        "requirement_json": requirement.model_dump(mode="json"),
    }
    repo.get_intelligence_package.return_value = {"usage": "development_test"}
    repo.create_version.return_value = {"id": "development_test-version"}
    monkeypatch.setattr(routes, "AUTH_ENABLED", False)
    monkeypatch.setattr(routes, "_repository", lambda: repo)
    return repo, requirement, request


def test_local_generation_and_development_execution_are_explicit_and_do_not_use_paid_services(
    monkeypatch,
):
    repo, _, request = setup_repo(monkeypatch)
    executor = MagicMock()
    executor.run_development.return_value = {"replayed": False, "usage": "development_test"}
    monkeypatch.setattr(
        routes.StrategyExecutionRepository, "from_environment", MagicMock(return_value=executor)
    )
    with app_client() as client:
        generated = client.post(
            "/sapi/research/strategies/requirements/1/generate-local",
            json={
                "intelligence_package_version": "development_test-package",
                "upper_threshold": 102,
                "lower_threshold": 99,
                "confirmed": True,
            },
        )
        execution = client.post(
            "/sapi/research/strategies/versions/development_test-version/development-runs",
            json=request.model_dump(mode="json"),
        )
    assert generated.status_code == execution.status_code == 200
    assert "def strategy(bar)" in repo.create_version.call_args.kwargs["code"]
    assert repo.create_version.call_args.kwargs["code_review_state"] == "passed"
    assert executor.run_development.call_args.args[0] == "admin"


def test_unregistered_executor_is_rejected_and_client_completion_cannot_fake_success(monkeypatch):
    repo, _, request = setup_repo(monkeypatch)
    repo.get_version.return_value = {
        "lifecycle_state": "confirmed",
        "instrument_code": "FCT_T_MAIN",
    }
    repo.create_attempt.side_effect = lambda *args: args[2] if len(args) > 2 else {}
    repo.get_attempt.return_value = {"status": "queued"}
    with app_client() as client:
        response = client.post(
            "/sapi/research/strategies/versions/v1/attempts",
            json={
                "execution_class": "experimental",
                "idempotency_key": "development_test-old-profile",
                "network_policy": "dream_only",
            },
        )
        completion = client.post(
            "/sapi/research/strategies/attempts/a1/complete",
            json={
                "usage": "development_test",
                "instrument_code": "FCT_T_MAIN",
                "data_snapshot_version": "development_test-v1",
                "trade_count": 0,
                "order_count": 0,
                "zero_trade_reason": "no_signal",
            },
        )
    assert response.status_code == 200
    assert repo.create_attempt.call_args.args[2]["status"] == "rejected"
    assert response.json()["data"]["preflight"]["business_status"] == "blocked"
    assert completion.status_code == 409
    repo.complete_attempt.assert_not_called()


def test_development_conflict_and_missing_version_use_business_errors(monkeypatch):
    setup_repo(monkeypatch)
    executor = MagicMock()
    monkeypatch.setattr(
        routes.StrategyExecutionRepository, "from_environment", MagicMock(return_value=executor)
    )
    request = development_strategy_case()[2].model_dump(mode="json")
    with app_client() as client:
        for error, status in [
            (ValueError("idempotency_key_conflict"), 409),
            (LookupError("missing"), 404),
        ]:
            executor.run_development.side_effect = error
            response = client.post(
                "/sapi/research/strategies/versions/v1/development-runs", json=request
            )
            assert response.status_code == status


def test_development_reference_is_not_included_in_a_research_package_and_changes_are_versioned():
    from backend.strategy.p7_contracts import IntelligenceReference

    requirement, _, request = development_strategy_case()
    reference = IntelligenceReference(
        usage="development_test",
        reference_type="market_data",
        reference_id="development_test-price",
        version="v1",
        available_at=request.snapshot.quotes[0].available_at,
        quality_state="qualified",
        eligible=True,
    )
    package = build_intelligence_package(
        requirement, [reference], data_cutoff=request.snapshot.validation_cutoff_at
    )
    requirement.usage = "research"
    research = build_intelligence_package(
        requirement, [reference], data_cutoff=request.snapshot.validation_cutoff_at
    )
    assert package.usage == "development_test" and len(package.facts) == 1
    assert research.facts == [] and len(research.excluded_references) == 1
    assert research.package_version != package.package_version
