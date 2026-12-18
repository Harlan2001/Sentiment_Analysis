"""Scoped T11 fixtures: no TRUNCATE, no production access, no real holdings."""

import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from uuid import uuid4

import pytest

from backend.portfolio.p6_contracts import PortfolioPositionsContract
from backend.portfolio.p6_risk import calculate_portfolio_risk
from backend.repositories.portfolio_repository import (
    PortfolioValidationError,
    PortfolioVersionConflictError,
)
from backend.repositories.portfolio_research_repository import PortfolioResearchRepository
from tests.unit.test_p6_qualification import NOW, sample

pytestmark = pytest.mark.integration


@pytest.fixture
def research_case(mysql_conn, test_db_name, request):
    with mysql_conn.cursor() as cursor:
        cursor.execute("SELECT DATABASE()")
        assert cursor.fetchone()[0] == test_db_name and test_db_name.endswith("_test")
    portfolio_id = str(uuid4())
    owner = "t11-scoped-validation"

    def cleanup():
        # Register before the first write; cascading FKs remove only this owned case.
        with mysql_conn.cursor() as cursor:
            cursor.execute(
                "DELETE FROM research_portfolios WHERE id=%s AND owner_username=%s",
                (portfolio_id, owner),
            )
        mysql_conn.commit()

    request.addfinalizer(cleanup)
    with mysql_conn.cursor() as cursor:
        cursor.execute(
            """INSERT INTO research_portfolios
               (id,owner_username,name,description,size_amount,as_of_date,status,version)
               VALUES (%s,%s,'T11 TEST FIXTURE - NOT REAL HOLDINGS',
                       'Synthetic arithmetic validation; never formally eligible',0,%s,'active',1)""",
            (portfolio_id, owner, NOW.date()),
        )
    repo = PortfolioResearchRepository()
    payload = repo.save_profile(
        owner,
        portfolio_id,
        expected_version=1,
        profile={
            "mode": "simulated_position",
            "base_currency": "CNY",
            "hypothetical_capital": None,
            "input_source": "manual",
        },
    )
    params = []
    for asset in (
        "china_government_bond",
        "credit_bond",
        "china_government_bond_futures",
        "us_treasury",
    ):
        contract, parameter = sample(asset, "USD" if asset == "us_treasury" else "CNY")
        position = contract.positions[0]
        if asset != "china_government_bond_futures":
            position.instrument_id = "T11-TEST-" + asset.upper()
        position.data_as_of = NOW
        position.input_parameter_json = {
            "usage": "test_fixture",
            "validation_task": "T11",
            "source": "synthetic_arithmetic_not_market_data",
        }
        payload = repo.add_position(
            owner,
            portfolio_id,
            expected_version=payload["portfolio"]["version"],
            position=position.model_dump(exclude={"id", "version"}),
        )
        saved = next(
            p for p in payload["positions"] if p["instrument_id"] == position.instrument_id
        )
        parameter.position_id = saved["id"]
        parameter.provenance.instrument_id = saved["instrument_id"]
        params.append(parameter)
    for parameter in params:
        parameter.portfolio_version = payload["portfolio"]["version"]
    return SimpleNamespace(
        id=portfolio_id,
        owner=owner,
        repo=repo,
        conn=mysql_conn,
        contract=PortfolioPositionsContract.model_validate(payload),
        params=params,
    )


def test_four_assets_missing_and_arithmetic_receipts_roundtrip(research_case):
    f = research_case
    missing = calculate_portfolio_risk(f.contract, [], valuation_as_of=NOW)
    assert len(missing.results) == 8
    assert all(r.value is None and r.result_state == "missing_data" for r in missing.results)
    missing_id = f.repo.save_risk_run(f.owner, f.id, missing, "client-label-is-not-identity")
    arithmetic = calculate_portfolio_risk(
        f.contract, f.params, valuation_as_of=NOW, allow_test_parameters=True
    )
    assert len(arithmetic.results) == 8
    assert all(
        r.value is not None
        and r.test_only
        and not r.formal_eligible
        and r.result_state == "degraded"
        for r in arithmetic.results
    )
    arithmetic_id = f.repo.save_risk_run(f.owner, f.id, arithmetic, "same-client-label")
    assert missing_id != arithmetic_id
    run, rows = f.repo.load_risk_run_results(f.owner, f.id, arithmetic_id)
    assert run["parameter_snapshot_id"] == "sha256:" + arithmetic.parameter_digest
    assert run["status"] == "degraded"
    assert len(rows) == 8 and all(r.test_only and not r.formal_eligible for r in rows)
    assert [r.value for r in rows] == [r.value for r in arithmetic.results]
    for row in rows:
        manifest = next(
            s.removeprefix("parameter_snapshot:")
            for s in row.assumptions
            if s.startswith("parameter_snapshot:")
        )
        assert json.loads(manifest)["provenance"]["is_test_fixture"] is True
    with f.conn.cursor() as cursor:
        cursor.execute("SELECT status FROM research_risk_runs WHERE id=%s", (missing_id,))
        assert cursor.fetchone()[0] == "missing_data"


def test_concurrent_idempotency_and_version_conflict(research_case):
    f = research_case
    response = calculate_portfolio_risk(
        f.contract, f.params, valuation_as_of=NOW, allow_test_parameters=True
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(
            pool.map(
                lambda _: f.repo.save_risk_run(f.owner, f.id, response, "same-client-label"),
                range(2),
            )
        )
    assert ids[0] == ids[1]
    assert f.repo.save_risk_run(f.owner, f.id, response, "different-client-label") == ids[0]
    position = f.contract.positions[0]
    with pytest.raises(PortfolioValidationError, match="labels cannot be removed"):
        f.repo.update_position(
            f.owner,
            f.id,
            str(position.id),
            expected_version=f.contract.portfolio.version,
            changes={"input_parameter_json": {"usage": "real"}},
        )
    metadata = {"usage": "test_fixture", "source_version": "test-update"}
    updated = f.repo.update_position(
        f.owner,
        f.id,
        str(position.id),
        expected_version=f.contract.portfolio.version,
        changes={"input_parameter_json": metadata},
    )
    assert (
        next(p for p in updated["positions"] if p["id"] == position.id)["input_parameter_json"]
        == metadata
    )
    f.repo.update_position(
        f.owner,
        f.id,
        str(position.id),
        expected_version=updated["portfolio"]["version"],
        changes={"market_value": 100},
    )
    with pytest.raises(PortfolioVersionConflictError):
        f.repo.save_risk_run(f.owner, f.id, response, "stale-version")
    with f.conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM research_risk_runs WHERE portfolio_id=%s", (f.id,))
        assert cursor.fetchone()[0] == 1
