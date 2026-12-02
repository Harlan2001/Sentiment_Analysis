"""Real MySQL persistence and optimistic-concurrency checks for home layouts."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from backend.repositories.workbench_home_repository import (
    HomeLayoutConflictError,
    WorkbenchHomeRepository,
)

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clean(mysql_conn, clean_tables):
    with mysql_conn.cursor() as cursor:
        cursor.execute("SHOW TABLES LIKE %s", ("workbench_home_layouts",))
        if not cursor.fetchone():
            pytest.skip("测试库尚未包含 workbench_home_layouts，请先执行结构重建")
    clean_tables("workbench_home_layouts")


def _config(y: int = 0) -> dict:
    return {
        "schema_version": 1,
        "layouts": {
            "desktop": {"items": [{"id": "market_snapshot", "x": 0, "y": y, "w": 12, "h": 4}]},
            "mobile": {"items": [{"id": "market_snapshot", "x": 0, "y": y, "w": 4, "h": 4}]},
        },
    }


def test_real_db_round_trip_owner_isolation_and_stale_update(mysql_conn):
    repository = WorkbenchHomeRepository.from_environment()
    assert repository.get("home-alice") is None

    created = repository.save("home-alice", expected_revision=0, config=_config())
    assert created["revision"] == 1
    assert created["config"]["layouts"]["desktop"]["items"][0]["y"] == 0
    assert created["updated_at"] is not None
    assert repository.get("home-bob") is None

    updated = repository.save("home-alice", expected_revision=1, config=_config(6))
    assert updated["revision"] == 2
    assert updated["config"]["layouts"]["desktop"]["items"][0]["y"] == 6
    with pytest.raises(HomeLayoutConflictError):
        repository.save("home-alice", expected_revision=1, config=_config(10))
    assert repository.get("home-alice")["revision"] == 2

    with mysql_conn.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM workbench_home_layouts WHERE owner_username=%s", ("home-alice",))
        assert cursor.fetchone()[0] == 1


def _competing_save(username: str, expected_revision: int, configs: list[dict]):
    barrier = Barrier(len(configs))

    def save(config: dict):
        repository = WorkbenchHomeRepository.from_environment()
        barrier.wait(timeout=10)
        try:
            return ("saved", repository.save(username, expected_revision=expected_revision, config=config))
        except HomeLayoutConflictError:
            return ("conflict", None)

    with ThreadPoolExecutor(max_workers=len(configs)) as executor:
        return list(executor.map(save, configs))


def test_real_db_only_one_first_insert_can_win():
    outcomes = _competing_save("home-first-race", 0, [_config(0), _config(6)])
    assert sorted(outcome for outcome, _ in outcomes) == ["conflict", "saved"]
    saved = next(result for outcome, result in outcomes if outcome == "saved")
    assert saved["revision"] == 1

    persisted = WorkbenchHomeRepository.from_environment().get("home-first-race")
    assert persisted["revision"] == 1
    assert persisted["config"] == saved["config"]


def test_real_db_only_one_same_revision_update_can_win():
    repository = WorkbenchHomeRepository.from_environment()
    repository.save("home-update-race", expected_revision=0, config=_config())

    outcomes = _competing_save("home-update-race", 1, [_config(6), _config(10)])
    assert sorted(outcome for outcome, _ in outcomes) == ["conflict", "saved"]
    saved = next(result for outcome, result in outcomes if outcome == "saved")
    assert saved["revision"] == 2

    persisted = repository.get("home-update-race")
    assert persisted["revision"] == 2
    assert persisted["config"] == saved["config"]
