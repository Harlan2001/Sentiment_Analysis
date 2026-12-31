import json
from contextlib import contextmanager
from datetime import date, datetime, timezone

import pytest

from backend.market_data.commentary import (
    ASSET_NAMES,
    MarketCommentaryRepository,
    facts,
    fingerprint,
    messages,
    package,
    present,
)
from backend.market_data.contracts import MATRIX, Observation, ValidationSnapshot
from scripts.run_test_demo import validate_target


@pytest.fixture
def snapshot():
    stamp = datetime(2026, 12, 11, tzinfo=timezone.utc)
    records = []
    for asset, instruments in MATRIX.items():
        for instrument in instruments:
            future = asset == "cn_treasury_futures"
            records.append(Observation(
                asset_scope=asset, instrument_id=instrument, metric="close" if future else "yield",
                dataset_kind="futures_price" if future else "curve_yield", value=100 if future else 2,
                unit="price_per_100_face" if future else "percent", observed_at=stamp,
                available_at=stamp, retrieved_at=stamp, source="development_test",
                source_version="development_test-v1", quality_status="validation_only",
                available_at_basis="first_seen_at_retrieval",
                contract=instrument.removeprefix("FUT_") + "2703" if future else None,
                rating="AAA" if asset == "credit_bond" else None,
                curve_type="medium_term_note" if asset == "credit_bond" else None,
            ))
    return ValidationSnapshot(snapshot_key="development_test", validation_cutoff_at=stamp,
                              observation_anchor_date=date(2026, 12, 11), records=records)


def response(snapshot):
    evidence = facts(snapshot)
    return {"sections": [
        {"asset_scope": asset, "headline": "实际曲线结构解读", "explanation": "仅从已提供的实际截面观测解释期限结构，不推断未提供的价格变化。",
         "watch": "关注后续真实数据和来源口径的变化。",
         "evidence_refs": [next(row["ref"] for row in evidence if row["asset_scope"] == asset)]}
        for asset in ASSET_NAMES
    ]}


def test_grounded_output_preserves_all_numbers_sources_and_no_formal_eligibility(snapshot):
    result = package(snapshot, json.dumps(response(snapshot)), model="development_test", usage={})
    assert len(result["facts"]) == 16
    assert result["facts"][0]["value"] == 2
    assert result["facts"][0]["source_version"] == "development_test-v1"
    assert result["input_fingerprint"] == fingerprint(snapshot)
    assert not result["formal_forecast_eligible"] and not result["formal_strategy_eligible"]
    assert "observations" in messages(snapshot)[1]["content"]


@pytest.mark.parametrize("problem", ["number", "unknown_ref", "cross_asset", "duplicate_asset", "duplicate_ref"])
def test_fabrication_or_citation_errors_are_not_published(snapshot, problem):
    reply = response(snapshot)
    first = reply["sections"][0]
    if problem == "number":
        first["headline"] = "未来收益率上涨100个基点"
    elif problem == "unknown_ref":
        first["evidence_refs"] = ["Q999"]
    elif problem == "cross_asset":
        first["evidence_refs"] = ["Q16"]
    elif problem == "duplicate_asset":
        reply["sections"][1] = dict(first)
    else:
        first["evidence_refs"] *= 2
    with pytest.raises(ValueError):
        package(snapshot, json.dumps(reply), model="development_test", usage={})


def test_missing_real_quote_stops_before_any_prompt_or_llm(snapshot):
    snapshot.records = snapshot.records[1:]
    with pytest.raises(ValueError, match="CN_GB_2Y"):
        messages(snapshot)


def test_latest_real_observation_wins_over_input_order(snapshot):
    earlier = snapshot.records[0].model_copy(update={"observed_at": datetime(2026, 12, 10, tzinfo=timezone.utc), "value": 1})
    snapshot.records.append(earlier)
    assert facts(snapshot)[0]["value"] == 2


def test_non_monotone_curve_cannot_be_published_as_monotonically_rising(snapshot):
    for row in snapshot.records:
        if row.instrument_id == "UST_5Y":
            row.value = 1
    reply = response(snapshot)
    reply["sections"][-1]["explanation"] = "截面覆盖短中长端期限，收益率随期限拉长而抬升。各期限观测日不一致。"
    with pytest.raises(ValueError, match="真实数值"):
        package(snapshot, json.dumps(reply), model="development_test", usage={})


def test_repository_refuses_production_before_insert(snapshot, monkeypatch):
    executed = []

    class Cursor:
        def execute(self, sql, *args):
            executed.append(sql)

        def fetchone(self):
            return {"db": "Sentiment_analysis"}

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    class Connection:
        def cursor(self):
            return Cursor()

    @contextmanager
    def connection():
        yield Connection()

    repository = MarketCommentaryRepository()
    monkeypatch.setattr(repository, "_connection", connection)
    with pytest.raises(ValueError, match="_test"):
        repository.save_test(snapshot, {"input_fingerprint": fingerprint(snapshot)})
    assert executed == ["SELECT DATABASE() AS db"]


def test_demo_refuses_production_and_unverified_hosts():
    uuid = "7f678dcf-c5dd-11ec-9b10-0242ac110002"
    validate_target("Sentiment_analysis_test", "10.253.50.134", 3306, uuid)
    with pytest.raises(ValueError):
        validate_target("Sentiment_analysis", "10.253.50.134", 3306, uuid)
    with pytest.raises(ValueError):
        validate_target("Sentiment_analysis_test", "other", 3306, uuid)


@pytest.mark.parametrize("has_snapshot,has_commentary", [(False, False), (True, False), (True, True)])
def test_read_endpoint_never_generates_or_writes(snapshot, monkeypatch, has_snapshot, has_commentary):
    from backend.repositories.market_snapshot_repository import MarketSnapshotRepository
    from backend.routers.market_data import market_commentary

    def get_snapshot(self, key):
        assert key == "t05-four-assets-20261215"
        return snapshot if has_snapshot else None

    monkeypatch.setattr(MarketSnapshotRepository, "get", get_snapshot)
    monkeypatch.setattr(MarketCommentaryRepository, "get", lambda self, snap: package(snapshot, json.dumps(response(snapshot)), model="development_test", usage={}) if has_commentary else None)

    def forbidden(*args, **kwargs):
        raise AssertionError("GET must not write or call an LLM")

    monkeypatch.setattr(MarketCommentaryRepository, "save_test", forbidden)
    result = market_commentary()["data"]
    assert result["state"] == ("available" if has_commentary else "not_generated")


def test_unverified_model_title_is_not_exposed_as_a_verified_change_claim(snapshot):
    raw = response(snapshot)
    raw["sections"][0]["headline"] = "国债曲线整体上移"
    saved = package(snapshot, json.dumps(raw), model="development_test", usage={})
    rendered = present(saved)
    assert rendered["sections"][0]["headline"] == "当前期限结构与研究关注"
    assert rendered["sections"][0]["model_draft_headline"] == "国债曲线整体上移"
    assert saved["sections"][0]["headline"] == "国债曲线整体上移"


@pytest.mark.parametrize("existing", [False, True])
def test_generation_needs_no_price_catalog_and_never_resubmits(snapshot, tmp_path, monkeypatch, existing):
    from unittest.mock import MagicMock, Mock

    from backend.common import database, llm_call
    from backend.config import config
    from backend.repositories.market_snapshot_repository import MarketSnapshotRepository
    from scripts import generate_market_commentary

    output = tmp_path / "result.json"
    monkeypatch.setattr("sys.argv", [
        "generate", "--snapshot-key", snapshot.snapshot_key, "--expected-server-uuid", "unit",
        "--execute", "--output", str(output),
    ])
    monkeypatch.setenv("MYSQL_TEST_DATABASE", "unit_test")
    monkeypatch.setattr(config, "MYSQL_CONFIG", {"database": "unit_test"})
    monkeypatch.setattr(config, "get_analysis_model_info", lambda _: {"provider_model": "unit"})
    monkeypatch.setattr(database, "DatabaseConfig", Mock())
    monkeypatch.setattr(database, "init_database", Mock())
    connection = MagicMock()
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = {"db": "unit_test", "uuid": "unit"}
    monkeypatch.setattr(database, "get_repo_connection", lambda: connection)
    monkeypatch.setattr(MarketSnapshotRepository, "get", lambda self, key: snapshot)
    monkeypatch.setattr(MarketCommentaryRepository, "get", lambda self, snap: {} if existing else None)
    save = Mock(return_value=13)
    monkeypatch.setattr(MarketCommentaryRepository, "save_test", save)
    chat = Mock(return_value=json.dumps(response(snapshot)))
    monkeypatch.setattr(llm_call, "llm_chat", chat)
    generate_market_commentary.main()
    report = json.loads(output.read_text())
    assert report["state"] == ("reused" if existing else "completed")
    assert report["requests"] == chat.call_count == save.call_count == int(not existing)
    if not existing:
        assert save.call_args.args[1]["usage"]["billed_amount"] is None
        assert chat.call_args.kwargs["max_tokens"] == 2000
