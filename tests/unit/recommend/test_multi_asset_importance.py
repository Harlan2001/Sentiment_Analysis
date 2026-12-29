"""Current-source scoring and publication without external models or a real DB."""

import json
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest

from backend.analysis import synthesis
from backend.config.config import MULTI_ASSET_IMPORTANCE_WEIGHTS, MULTI_ASSET_SCORE_VERSION
from backend.factor.pipeline_contracts import snapshot_hash
from backend.factor.service import execution_settings as factor_settings
from backend.recommend import scoring
from backend.recommend.importance import (
    asset_direction,
    compute_multi_asset_score,
    multi_asset_horizon_score,
)
from backend.repositories.base import serialize_row
from backend.repositories.factor_analysis_task_repository import FactorAnalysisTaskRepository
from backend.repositories.factor_pipeline_repository import FactorPipelineRepository
from backend.repositories.news_research_repository import NewsResearchRepository
from tests.unit.analysis.test_synthesis import explanation
from tests.unit.factor.test_factor_analysis_service import context


class State:
    def __init__(self):
        self.context = context()
        self.context.update(failed_assets=[], preserved_assets=[])
        self.news = {1: {"id": 1, "title": "央行政策", "source": "unit", "pub_time": "2026-11-22T00:00:00",
                         "content": "正文", "event_id": 2, "requested_model": "glm", "p2_status": "completed"}}
        self.blocks = {}
        self.scores = {}
        self.failures = []
        self.calls = []
        self.commits = 0
        self.rollbacks = 0
        self.allowed = True
        self.fail_events = set()
        settings = factor_settings("glm")
        self.p3 = {"id": 8, "news_id": 1, "event_id": 2, "p2_run_id": 5, "requested_model": "glm",
                   "owner_username": "internal-service", "status": "completed", "stage": "completed",
                   "error_message": None, "pipeline_version": settings.pipeline_version,
                   "prompt_sha256": settings.prompt_sha256, "context_sha256": snapshot_hash(self.context),
                   "task_key": FactorPipelineRepository.marker(self.context, settings)}
        self.factor_rows = []
        for i in self.context["impacts"]:
            self.factor_rows.append({
                "factor_id": 4, "name": "政策传导", "category": "POLICY", "stable_key": "public.policy",
                "event_id": 2, "impact_id": i["id"], "asset_scope": i["asset_scope"],
                "instrument_id": i["instrument_id"], "target_metric": i["target_metric"],
                "target_direction": i["target_direction"], "market_effect": i["market_effect"],
                "horizon": i["horizon"], "driver": i["reason"], "review_id": i["id"] + 300,
                "program_checks_json": {"passed": True}, "application_id": i["id"] + 100,
                "extraction_id": i["id"] + 200, "evidence_ids_json": [3], "definition_version": 1,
                "application_status": "eligible", "research_eligible": 1, "model_name": "glm",
            })
        self.proof = {"id": 90, "result_json": {"records": [{
            "outcome": "approved", "checks": {"passed": True},
            **{k: f[k] for k in ("application_id", "extraction_id", "review_id")},
        } for f in self.factor_rows]}}
        source = {"context": self.context, "task": self.p3, "factor_analysis": {"status": "completed"},
                  "publication": self.proof, "research_factors": [FactorAnalysisTaskRepository.factor_item(
                      {k: v for k, v in f.items() if k != "model_name"}, self.p3["task_key"])
                      for f in self.factor_rows]}
        self.settings = synthesis.execution_settings("glm", as_of=datetime(2026, 12, 25, tzinfo=timezone.utc))
        from backend.analysis.analysis_schemas import MultiAssetDecision

        self.synth = {"id": 6, "p3_task_id": 8, "event_id": 2, "requested_model": "glm",
                      "task_key": synthesis.task_key(source, self.settings), "context_sha256": synthesis.input_digest(source),
                      "status": "completed", "stage": "completed", "error_message": None,
                      "result_json": synthesis.assemble_result(source, self.settings,
                          MultiAssetDecision.model_validate(explanation(source)))}


class Connection:
    def __init__(self, state):
        self.state = state
        self.pending = []
        self.logs = []
        self.event = None
        self.lastrowid = 99

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def cursor(self):
        return self

    def execute(self, sql, params=()):
        assert sql.count("%s") == len(params)
        if "FROM research_public_event WHERE id=%s FOR UPDATE" in sql:
            self.event = params[0]
        if "INSERT INTO task_runs" in sql:
            self.logs.append({"payload_json": json.loads(params[3]), "error_message": None})
        if "UPDATE task_runs" in sql:
            self.logs[-1]["error_message"] = params[4]
        return 1

    def executemany(self, sql, rows):
        if self.event in self.state.fail_events:
            raise RuntimeError("labelled scoring failure")
        fields = sql.split("(", 1)[1].split(")", 1)[0].split(",")
        for row in rows:
            assert sql.count("%s") == len(row)
            self.pending.append(dict(zip([f.strip() for f in fields], row)))

    def commit(self):
        self.state.commits += 1
        for row in self.pending:
            self.state.scores[(row["news_id"], row["score_version"])] = row
        self.state.failures.extend(self.logs)
        self.pending.clear()
        self.logs.clear()

    def rollback(self):
        self.state.rollbacks += 1
        self.pending.clear()
        self.logs.clear()


class Reader(NewsResearchRepository):
    def __init__(self, state):
        self.state = state

    @contextmanager
    def _connection(self):
        conn = Connection(self.state)
        try:
            yield conn
        except BaseException:
            conn.rollback()
            raise

    def _rows(self, conn, sql, params=()):
        assert sql.count("%s") == len(params), sql
        sql = " ".join(sql.split())
        self.state.calls.append((sql, tuple(params)))
        st, rows = self.state, []
        if sql.startswith("SELECT n.*,t.event_id"):
            rows = [n for nid, n in st.news.items() if nid in params]
        elif "SUM(block_type=" in sql:
            rows = [{"news_id": nid, **b} for nid, b in st.blocks.items() if nid in params]
        elif "SELECT news_id,image_url" in sql:
            rows = []
        elif sql.startswith("SELECT * FROM research_factor_analysis_task"):
            rows = [st.p3]
        elif sql.startswith("SELECT n.id AS news_id"):
            rows = [{"news_id": 1, "pub_time": st.context["pub_time"], "p2_task_id": 9,
                     "event_id": 2, "requested_model": "glm", "owner_username": "internal-service"}]
        elif sql.startswith("SELECT id,canonical_title"):
            rows = [st.context["event"]]
        elif sql.startswith("SELECT l.event_id AS linked_event_id"):
            rows = [{"linked_event_id": 2, **e} for e in st.context["evidence"]]
        elif sql.startswith("SELECT id,event_id,asset_scope"):
            rows = [{**{k: v for k, v in i.items() if k not in {
                "transmission_path", "decomposition", "invalidations", "evidence_ids"}},
                **{f + "_json": i[f] for f in ("transmission_path", "decomposition", "invalidations", "evidence_ids")}}
                for i in st.context["impacts"]]
        elif sql.startswith("SELECT id,task_name,result_json"):
            rows = [{"id": 5, "task_name": "event_analysis:9", "result_json": {"failed_assets": []}}]
        elif "task_name='factor_event_publication'" in sql:
            rows = [{**st.proof, "idempotency_key": st.p3["task_key"]}]
        elif sql.startswith("SELECT f.factor_id"):
            rows = st.factor_rows if st.allowed else []
        elif "FROM research_event_synthesis_task" in sql:
            if "task_key IN" in sql:
                rows = [st.synth] if st.synth["task_key"] in params else []
            else:
                rows = [st.synth] if st.synth["id"] in params else []
        elif "FROM news_importance_score" in sql:
            rows = [v for (nid, version), v in st.scores.items() if nid in params and version in params]
        elif "task_name='news_importance_scoring'" in sql:
            rows = st.failures
        elif "SELECT n.id FROM news n JOIN research_event_analysis_task" in sql:
            rows = [{"id": nid} for nid, n in st.news.items() if n["pub_time"] >= "2026-11-22"]
        elif sql.startswith("SELECT n.id FROM news n WHERE"):
            # Validate exhaustive keyset paging with the actual candidate generator.
            after, end = params[:2]
            start = params[2] if "pub_time>=" in sql else None
            rows = [{"id": nid} for nid, n in sorted(st.news.items()) if nid > after
                    and (start is None or datetime.fromisoformat(n["pub_time"]) >= start)
                    and datetime.fromisoformat(n["pub_time"]) <= end][:500]
        elif "FROM analysis" in sql or "FROM news_factor" in sql:
            rows = []
        else:
            raise AssertionError(sql)
        return [serialize_row(deepcopy(row)) for row in rows]


@pytest.fixture
def case(monkeypatch):
    state = State()
    original = synthesis.execution_settings
    monkeypatch.setattr(synthesis, "execution_settings", lambda model, **kwargs:
                        original(model, as_of=kwargs.get("as_of", state.settings.as_of)))
    reader = Reader(state)
    return state, reader


def data(case):
    return case[1].load_current_many([1])[1]["score_input"]


def test_current_batch_matches_single_pipeline_snapshot_and_provenance(case):
    st, reader = case
    item = reader.load_current_many([1])[1]
    assert item["score_input"] is not None
    assert synthesis.input_digest(item["source"]) == st.synth["context_sha256"]
    assert len(item["source"]["research_factors"]) == 7
    assert item["score_input"].provenance["synthesis_task_id"] == 6
    assert not any("FROM analysis" in sql or "FROM news_factor " in sql for sql, _ in st.calls)


def test_seven_signal_hand_calculation_and_duplicate_applications(case):
    d = data(case)
    result = compute_multi_asset_score(d)
    assert sum(MULTI_ASSET_IMPORTANCE_WEIGHTS.values()) == pytest.approx(1)
    expected = 100 * (.18 + .08 * .65 + .20 + .10 * .2 + .07 + .03) / .74
    assert result.score == pytest.approx(round(expected, 4))
    assert result.factor_count == 1 and result.signals["components"]["s_hit"] is None
    assert result.signals["components"]["s_agreement"] is None
    d.factors *= 3
    assert compute_multi_asset_score(d).score == result.score


def test_highest_complete_group_not_average_or_cross_group_maxima(case):
    d = data(case)
    d.factors = [f for f in d.factors if f["asset_scope"] == "cgb"]
    for i in d.impacts:
        i["horizon"] = "long" if i["asset_scope"] != "cgb" else "short"
    result = compute_multi_asset_score(d)
    assert result.signals["raw"]["selected_asset"] == "cgb"
    assert result.signals["components"]["s_horizon"] == .65
    assert result.score == max(a["score"] for a in result.signals["asset_components"].values())
    assert multi_asset_horizon_score("5D") == .5


def test_date_missing_current_synthesis_and_revoked_qualification_are_not_scored(case):
    st, reader = case
    assert data(case)
    st.allowed = False
    item = reader.load_current_many([1])[1]
    assert not item["source"]["research_factors"] and item["score_input"] is None
    st.allowed = True
    st.p3["status"] = "failed"
    assert reader.load_current_many([1])[1]["score_input"] is None
    st.news[1]["pub_time"] = "2026-11-21T23:59:59"
    assert reader.load_current_many([1])[1]["score_input"] is None


def test_mixed_and_conflicted_directions_do_not_become_neutral(case):
    impacts = data(case).impacts
    ust = [deepcopy(i) for i in impacts if i["asset_scope"] == "ust"]
    ust[-1].update(target_direction="up", market_effect="bearish")
    assert asset_direction(ust) == (None, "mixed")
    assert asset_direction(ust, instrument_id="2Y") == ("positive", "identified")
    ust.append({**ust[-1], "id": 999, "target_direction": "down", "market_effect": "bullish"})
    assert asset_direction(ust) == (None, "conflicted")
    assert asset_direction([]) == (None, "unavailable")


def test_preview_idempotence_metadata_and_reprint_scoring(case):
    st, reader = case
    st.news[2] = {**st.news[1], "id": 2, "title": "转载新闻"}
    st.blocks[2] = {"table_cnt": 1, "img_cnt": 1, "heading_cnt": 2}
    preview = scoring.score_many([1, 2], dry_run=True, research_repository=reader)
    assert preview["eligible"] == 2 and not st.scores and st.commits == 0
    first = scoring.score_many([1, 2], research_repository=reader)
    assert first["written"] == 2 and st.commits == 1
    assert scoring.score_many([1, 2], research_repository=reader)["unchanged"] == 2
    assert st.scores[(2, MULTI_ASSET_SCORE_VERSION)]["importance_score"] > st.scores[(1, MULTI_ASSET_SCORE_VERSION)]["importance_score"]
    payload = reader.project_news_many([1], asset_scope="cgb")[1]
    assert payload["score_status"] == "completed" and payload["direction"] == "positive"
    assert len(payload["asset_impacts"]) == 7 and not payload["factors"]
    assert all(f["asset_scope"] == "cgb" for f in payload["research_factors"])
    assert len(reader.project_news_many([1])[1]["research_factors"]) == 7
    assert len(reader.project_news_many([1], asset_scope="cgb", include_all_factors=True)[1]["research_factors"]) == 7


def test_shared_factor_keeps_all_applications_and_counts_once_in_each_asset_board(case):
    from backend.recommend.rankings import build_rankings

    _, reader = case
    scoring.score_many([1], research_repository=reader)
    for scope in ("cgb", "credit", "futures", "ust"):
        result = build_rankings(90, repository=reader, asset_scope=scope)
        assert result["hot_factors"][0]["factor_ref"] == "r-4"
        assert result["hot_factors"][0]["news_count"] == 1


def test_changed_title_and_current_p2_hide_stale_high_scores(case):
    st, reader = case
    scoring.score_many([1], research_repository=reader)
    st.news[1]["title"] = "新标题"
    assert reader.project_news_many([1])[1]["score_status"] == "outdated"
    scoring.score_many([1], research_repository=reader)
    assert reader.project_news_many([1])[1]["score_status"] == "completed"
    st.context["impacts"][0]["reason"] = "updated P2"
    view = reader.project_news_many([1])[1]
    assert view["importance_score"] is None and view["score_status"] == "outdated"


def test_post_commit_score_failure_stays_separate_and_is_visible(case, monkeypatch):
    st, reader = case
    st.fail_events.add(2)
    result = scoring.score_many([1], research_repository=reader)
    assert result["failed"] == 1 and not st.scores and st.rollbacks == 1
    assert reader.project_news_many([1])[1]["score_status"] == "failed"
    assert st.synth["status"] == "completed" and st.p3["status"] == "completed"
    st.fail_events.clear()
    scoring.score_many([1], research_repository=reader)
    assert reader.project_news_many([1])[1]["score_status"] == "completed"
    monkeypatch.setattr(scoring, "score_synthesis_news", Mock(side_effect=RuntimeError("db unavailable")))
    assert scoring.score_completed_synthesis(6)["failed"] == 1


def test_source_changes_between_read_and_write_cannot_overwrite_current_score(case, monkeypatch):
    st, reader = case
    original = reader.load_current_many

    def load(*args, **kwargs):
        if kwargs.get("lock"):
            st.context["impacts"][0]["reason"] = "new P2 during scoring"
        return original(*args, **kwargs)

    monkeypatch.setattr(reader, "load_current_many", load)
    assert scoring.score_many([1], research_repository=reader)["pending"] == 1
    assert not st.scores


def test_research_reads_are_batched_for_reprints_and_exhaust_all_pages(case):
    st, reader = case
    st.news.update({n: {**st.news[1], "id": n} for n in range(2, 1005)})
    reader.load_current_many([1])
    count = len(st.calls)
    st.calls.clear()
    assert len(reader.load_current_many(list(range(1, 501)))) == 500
    assert len(st.calls) == count  # Fixed query groups, not a query per article/application.
    preview = scoring.score_all(dry_run=True, research_repository=reader, batch_size=123,
                                end_time="2026-12-25")
    assert preview["eligible"] == 1004 and not st.scores
    assert not any("OFFSET" in sql for sql, _ in st.calls)


def test_no_scoreable_groups_is_not_zero_and_unknown_version_is_rejected(case):
    d = data(case)
    for i in d.impacts:
        i["analysis_state"] = "analysis_failed"
    assert compute_multi_asset_score(d) is None
    with pytest.raises(ValueError):
        scoring.score_news_ids([1], version="v1")


def test_history_keeps_readonly_v1_score_and_explicit_cgb_direction(case, monkeypatch):
    st, reader = case
    st.news[1]["pub_time"] = "2026-11-21T23:59:59"
    st.scores[(1, "v1")] = {"news_id": 1, "score_version": "v1", "importance_score": 88,
                            "signals_json": {"s_direction": 1}, "top_category": "POLICY"}
    original = reader._rows

    def rows(conn, sql, params=()):
        if "FROM analysis" in sql:
            return [{"news_id": 1, "direction": "positive", "reason": "历史", "model": "glm"}]
        return original(conn, sql, params)

    monkeypatch.setattr(reader, "_rows", rows)
    item = reader.project_news_many([1], asset_scope="cgb")[1]
    assert item["importance_score"] == 88 and item["score_version"] == "v1"
    assert item["direction"] == item["asset_directions"]["cgb"]["direction"] == "positive"
    assert item["asset_directions"]["ust"]["direction"] is None
    assert scoring.score_many([1], research_repository=reader)["pending"] == 1
