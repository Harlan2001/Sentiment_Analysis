"""Stage 4 uses the existing score table; every model in this fixture is mocked."""

import json

import pytest

from backend.config.config import MULTI_ASSET_SCORE_VERSION
from backend.recommend import scoring
from backend.repositories.news_research_repository import NewsResearchRepository
from tests.integration.test_event_synthesis_db import synthesis_case as synthesis_case
from tests.integration.test_p2_p3_pipeline_db import queued_case as queued_case

pytest_plugins = ["tests.integration.factor_pipeline_fixtures"]
pytestmark = pytest.mark.integration


def test_synthesis_scores_once_and_reads_current_seven_signals(synthesis_case):
    f = synthesis_case
    _, task = f.publish_p3()
    f.execute_synthesis(task)
    calls = (list(f.p3_calls), list(f.synthesis_calls))
    reader = NewsResearchRepository.from_environment()
    item = reader.project_news_many([f.news_id])[f.news_id]
    assert item["score_status"] == "completed"
    assert item["score_version"] == MULTI_ASSET_SCORE_VERSION
    assert item["score_signals"]["s_agreement"] is None
    assert item["score_signals"]["s_hit"] is None
    with f.conn.cursor() as cur:
        cur.execute("SELECT importance_score,signals_json FROM news_importance_score WHERE news_id=%s AND score_version=%s",
                    (f.news_id, MULTI_ASSET_SCORE_VERSION))
        value, raw = cur.fetchone()
    signals = json.loads(raw) if isinstance(raw, str) else raw
    assert len(signals["weights"]) == 7
    assert float(value) == pytest.approx(max(g["score"] for g in signals["asset_components"].values()), abs=0.001)
    assert scoring.score_many([f.news_id])["unchanged"] == 1
    assert calls == (f.p3_calls, f.synthesis_calls)


def test_revoked_factor_hides_old_score_before_ranking(synthesis_case):
    f = synthesis_case
    _, task = f.publish_p3()
    f.execute_synthesis(task)
    with f.conn.cursor() as cur:
        cur.execute("UPDATE research_factor_application SET research_eligible=0 WHERE factor_id IN "
                    "(SELECT factor_id FROM research_factor_event WHERE event_id=%s)", (f.event_id,))
    f.conn.commit()
    item = NewsResearchRepository.from_environment().project_news_many([f.news_id])[f.news_id]
    assert item["score_status"] == "outdated"
    assert item["importance_score"] is item["final_score"] is None
    assert scoring.score_many([f.news_id])["pending"] == 1


def test_metadata_backfill_does_not_rerun_models_and_respects_start(synthesis_case):
    f = synthesis_case
    _, task = f.publish_p3()
    f.execute_synthesis(task)
    calls = (list(f.p3_calls), list(f.synthesis_calls))
    with f.conn.cursor() as cur:
        cur.execute("UPDATE news SET title=CONCAT(title,' 央行降息') WHERE id=%s", (f.news_id,))
    f.conn.commit()
    preview = scoring.score_many([f.news_id], dry_run=True)
    assert preview["eligible"] == 1 and preview["written"] == 0
    assert scoring.score_many([f.news_id])["written"] == 1
    with f.conn.cursor() as cur:
        cur.execute("UPDATE news SET pub_time='2026-11-21 23:59:59' WHERE id=%s", (f.news_id,))
    f.conn.commit()
    assert scoring.score_many([f.news_id])["pending"] == 1
    item = NewsResearchRepository.from_environment().project_news_many([f.news_id])[f.news_id]
    assert item["score_version"] == "v1" and item["importance_score"] is None
    assert calls == (f.p3_calls, f.synthesis_calls)
