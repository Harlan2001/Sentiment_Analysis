"""Owned metadata only; existing actual quote snapshot is not changed."""
import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from backend.market_data.commentary import VERSION, MarketCommentaryRepository, fingerprint, package
from backend.repositories.market_snapshot_repository import MarketSnapshotRepository

pytestmark = pytest.mark.integration


def test_concurrent_commentary_idempotency_and_source_binding(mysql_conn, test_db_name):
    assert test_db_name.endswith("_test")
    real = MarketSnapshotRepository().get("t05-four-assets-20261215")
    if real is None:
        pytest.skip("需要已导入的真实四资产验收快照；不在测试中伪造行情")
    snapshot = real.model_copy(update={"snapshot_key": "development_test_commentary_" + uuid4().hex})
    refs = {asset: f"Q{index * 4 + 1}" for index, asset in enumerate((
        "cn_gov_bond", "credit_bond", "cn_treasury_futures", "us_treasury"
    ))}
    response = {"sections": [
        {"asset_scope": asset, "headline": "开发测试引用校验", "explanation": "这段明确标记为开发测试的文字仅验证保存与读取，不宣称模型结果。",
         "watch": "检查来源引用绑定与幂等性。", "evidence_refs": [ref]}
        for asset, ref in refs.items()
    ]}
    result = package(snapshot, json.dumps(response), model="development_test", usage={"requests": 0})
    key = "market-commentary:" + fingerprint(snapshot)
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            ids = list(pool.map(lambda _: MarketCommentaryRepository().save_test(snapshot, result), range(4)))
        assert len(set(ids)) == 1
        loaded = MarketCommentaryRepository().get(snapshot)
        assert loaded["model"] == "development_test"
        assert len(loaded["facts"]) == 16 and not loaded["formal_forecast_eligible"]
        with mysql_conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM task_runs WHERE idempotency_key=%s", (key,))
            assert cursor.fetchone()[0] == 1
    finally:
        with mysql_conn.cursor() as cursor:
            cursor.execute("DELETE FROM task_runs WHERE task_name=%s AND idempotency_key=%s", (VERSION, key))
        mysql_conn.commit()
