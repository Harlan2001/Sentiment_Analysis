import pymysql

from backend.repositories.research_factor_repository import ResearchFactorRepository


def test_list_factors_falls_back_to_legacy_when_p3_tables_are_not_deployed(monkeypatch):
    repository = ResearchFactorRepository()
    monkeypatch.setattr(
        repository,
        "_load_research_factor_rows",
        lambda: (_ for _ in ()).throw(
            pymysql.err.ProgrammingError(1146, "research_factor_definition is missing")
        ),
    )
    monkeypatch.setattr(
        repository,
        "_load_legacy_factor_rows",
        lambda: [
            {
                "id": 7,
                "code": "POLICY_RATE",
                "name": "政策利率",
                "category": "货币政策",
                "factor_type": "event",
                "activity_365d": 3,
                "activity_30d": 1,
                "activity_7d": 0,
                "latest_event_at": "2026-11-30T08:00:00",
                "historical_sample_count": 0,
                "historical_hit_rate": None,
                "historical_majority_base": None,
            }
        ],
    )

    items = repository.list_factors(asset_scope="cgb")

    assert len(items) == 1
    assert items[0]["id"] == 7
    assert items[0]["source"] == "legacy"
    assert items[0]["asset_scopes"] == ["cgb"]
    assert items[0]["historical_effectiveness"] == {
        "status": "insufficient_evidence",
        "sample_count": 0,
    }


def test_list_factors_does_not_hide_unexpected_research_schema_errors(monkeypatch):
    repository = ResearchFactorRepository()
    monkeypatch.setattr(
        repository,
        "_load_research_factor_rows",
        lambda: (_ for _ in ()).throw(
            pymysql.err.ProgrammingError(1054, "unknown column")
        ),
    )

    try:
        repository.list_factors()
    except pymysql.err.ProgrammingError as exc:
        assert exc.args[0] == 1054
    else:
        raise AssertionError("非缺表错误不得被降级逻辑吞掉")
