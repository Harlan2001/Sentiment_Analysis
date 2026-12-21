from datetime import timedelta

import pytest
from pydantic import ValidationError

from backend.repositories.event_study_repository import StudyPlan, local_time, snapshot_marks
from tests.unit.research.test_event_study import BASE, calendar


def test_plan_bounds_and_calendar_identity():
    data = dict(
        application_ids=[1],
        validation_cutoff_at=BASE,
        expected_server_uuid="unit",
        snapshot_key="fixture",
        calendars={"ust": calendar()},
    )
    assert StudyPlan(**data).application_ids == [1]
    for change in [
        {"application_ids": [1, 1]},
        {"application_ids": [0]},
        {"validation_cutoff_at": BASE - timedelta(days=2)},
        {"calendars": {"cgb": calendar()}},
    ]:
        with pytest.raises(ValidationError):
            StudyPlan(**(data | change))
    assert local_time("2026-09-14 16:00:00", "Asia/Shanghai") == BASE
    assert local_time(BASE.isoformat(), "Asia/Shanghai") == BASE


def test_snapshot_adapter_preserves_unqualified_provenance_and_separates_prices():
    row = dict(
        asset_scope="us_treasury",
        instrument_id="UST_5Y",
        metric="yield",
        value=4.73,
        unit="percent",
        observed_at=BASE.isoformat(),
        available_at=BASE.isoformat(),
        retrieved_at=BASE.isoformat(),
        available_at_basis="first_seen_at_retrieval",
        observed_at_precision="date",
        source="fixture",
        source_version="fixture-version",
        quality_status="validation_only",
        quality_issues=["historical_available_at_unverified"],
    )
    rows = [
        row,
        row | {"asset_scope": "cn_gov_bond", "instrument_id": "CN_GB_5Y"},
        row | {"asset_scope": "credit_bond", "instrument_id": "AAA_MTN_5Y"},
        row
        | {
            "asset_scope": "cn_treasury_futures",
            "instrument_id": "FUT_T",
            "metric": "close",
            "contract": "T2703",
        },
        row | {"asset_scope": "cn_treasury_futures", "metric": "open_interest"},
    ]
    marks = snapshot_marks({"records": rows})
    assert len(marks) == 4 and marks[0].instrument_id == "5Y"
    assert marks[2].instrument_id == "AAA_MTN_5Y" and marks[3].metric == "futures_price"
    assert all(
        m.quality_status == "validation_only" and m.observed_at_precision == "date" for m in marks
    )
    with pytest.raises(ValueError, match="未知快照资产"):
        snapshot_marks({"records": [row | {"asset_scope": "unknown"}]})
