from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest

from backend.market_data.adapters import FixedSampleAdapter
from backend.market_data.contracts import ValidationSnapshot
from backend.repositories.market_snapshot_repository import MarketSnapshotRepository

pytestmark = pytest.mark.integration


@pytest.fixture
def manifest(mysql_conn, test_db_name):
    with mysql_conn.cursor() as cur:
        cur.execute("SELECT DATABASE()")
        assert cur.fetchone()[0] == test_db_name and test_db_name.endswith("_test")
    key = "t05-contract-" + uuid.uuid4().hex
    data = ValidationSnapshot(snapshot_key=key, validation_cutoff_at="2026-12-15T00:00:00Z",
        observation_anchor_date="2026-12-11", records=[{
            "asset_scope": "cn_gov_bond", "instrument_id": "CN_GB_2Y", "metric": "yield",
            "dataset_kind": "curve_yield", "value": 1, "unit": "percent",
            "observed_at": "2026-12-11T00:00:00+08:00", "available_at": "2026-12-14T18:00:00+08:00",
            "available_at_basis": "first_seen_at_retrieval", "source": "isolated_contract_fixture",
            "source_version": "test-v1", "retrieved_at": "2026-12-14T18:00:00+08:00",
            "quality_status": "validation_only"}])
    yield data
    with mysql_conn.cursor() as cur:
        cur.execute("DELETE FROM task_runs WHERE task_name='market_validation_snapshot' AND idempotency_key=%s", ("market-snapshot:" + key,))


def test_snapshot_round_trip_and_idempotence(manifest):
    repo = MarketSnapshotRepository()
    first = repo.save_test_snapshot(manifest)
    assert repo.save_test_snapshot(manifest) == first
    stored = repo.get(manifest.snapshot_key)
    assert stored == manifest
    assert FixedSampleAdapter(stored).read().coverage[0]["sample_count"] == 1


def test_snapshot_key_is_immutable(manifest):
    repo = MarketSnapshotRepository()
    repo.save_test_snapshot(manifest)
    changed = manifest.model_copy(deep=True)
    changed.records[0].value = 2
    with pytest.raises(ValueError):
        repo.save_test_snapshot(changed)
    assert repo.get(manifest.snapshot_key).records[0].value == 1


def test_concurrent_same_snapshot_creates_one_row(manifest):
    with ThreadPoolExecutor(max_workers=2) as pool:
        ids = list(pool.map(lambda _: MarketSnapshotRepository().save_test_snapshot(manifest), range(2)))
    assert ids[0] == ids[1]


def test_missing_snapshot_is_explicit(manifest):
    assert MarketSnapshotRepository().get(manifest.snapshot_key) is None
