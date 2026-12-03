"""P3真实测试库：FOMC公共事件→候选因子→独立审核→四资产应用。"""

from __future__ import annotations

import pytest

from backend.factor.research_factor import build_review_input
from backend.repositories.research_factor_repository import ResearchFactorRepository

pytestmark = pytest.mark.integration


@pytest.fixture(autouse=True)
def _clean(clean_tables):
    clean_tables(
        "research_transmission_relation",
        "research_signal_evaluation",
        "research_factor_application",
        "research_factor_lifecycle_event",
        "research_factor_review_run",
        "research_factor_event",
        "research_factor_alias",
        "research_factor_definition",
        "research_event_impact",
        "research_event_evidence_link",
        "research_evidence_item",
        "research_public_event",
        "research_event_family",
    )


def _fomc_event(mysql_conn) -> tuple[int, int, int]:
    """公开的2024-09-18 FOMC降息决定；模型部分使用确定性夹具。"""

    with mysql_conn.cursor() as cursor:
        cursor.execute(
            "INSERT INTO research_event_family(canonical_key,title) VALUES(%s,%s)",
            ("f" * 64, "FOMC政策利率决定"),
        )
        family_id = int(cursor.lastrowid)
        cursor.execute(
            """INSERT INTO research_public_event
                   (family_id,canonical_key,canonical_title,event_type,fact_state,summary,event_time,
                    event_time_precision,published_at,available_at,source_timezone,dedup_version)
               VALUES(%s,%s,%s,'central_bank_decision','fact',%s,%s,'minute',%s,%s,'America/New_York','p2-v1')""",
            (
                family_id,
                "e" * 64,
                "美联储将联邦基金利率目标区间下调50个基点",
                "FOMC于2024年9月会议决定降息50个基点。",
                "2024-09-18 14:00:00",
                "2024-09-18 14:00:00",
                "2024-09-18 14:00:00",
            ),
        )
        event_id = int(cursor.lastrowid)
        cursor.execute(
            """INSERT INTO research_evidence_item
                   (evidence_type,source_table,source_id,source_version,source_name,source_url,
                    content_nature,title,excerpt,published_at,available_at,content_hash,authorization_scope)
               VALUES('manual','fixture','fomc-2024-09-18','v1','Federal Reserve',
                      'https://www.federalreserve.gov/newsevents/pressreleases/monetary20240918a.htm',
                      'official_fact',%s,%s,%s,%s,%s,'public')""",
            (
                "Federal Reserve issues FOMC statement",
                "The Committee decided to lower the target range by 1/2 percentage point.",
                "2024-09-18 14:00:00",
                "2024-09-18 14:00:00",
                "a" * 64,
            ),
        )
        evidence_id = int(cursor.lastrowid)
        cursor.execute(
            """INSERT INTO research_event_evidence_link(event_id,evidence_id,relationship,quote_text)
               VALUES(%s,%s,'supports',%s)""",
            (event_id, evidence_id, "The Committee decided to lower the target range"),
        )
        cursor.execute(
            """INSERT INTO research_event_impact
                   (event_id,asset_scope,instrument_id,target_metric,target_direction,market_effect,
                    analysis_state,horizon,strength,confidence,reason,transmission_path_json,
                    decomposition_json,invalidations_json,evidence_ids_json,model_name,provider_model,
                    prompt_version,task_run_id,data_cutoff_at,is_current)
               VALUES(%s,'ust','UST_10Y','yield','down','bullish','impact_identified','1D-1W',
                      0.8,0.8,%s,'[\"政策利率下调\",\"美债收益率\"]','{}','[]',%s,
                      'mock-factor-extractor','deterministic-fixture','event-impact-v1',NULL,%s,1)""",
            (event_id, "政策路径下修可能推动美债收益率下行", f"[{evidence_id}]", "2024-09-18 14:00:00"),
        )
        impact_id = int(cursor.lastrowid)
    return event_id, evidence_id, impact_id


def test_fomc_factor_governance_and_multi_asset_applications(mysql_conn):
    event_id, evidence_id, impact_id = _fomc_event(mysql_conn)
    repo = ResearchFactorRepository.from_environment()
    extraction_payload = {
        "event_id": event_id,
        "impact_assessment_id": impact_id,
        "raw_factor_label": "美联储降息",
        "raw_category": "POLICY",
        "namespace": "public",
        "factor_type": "conceptual",
        "fact_state": "fact",
        "mapping_state": "candidate",
        "mapping_basis": "no_reliable_exact_match",
        "mapping_version": "p3-v1",
        "asset_scope": "ust",
        "instrument_id": "UST_10Y",
        "target_metric": "yield",
        "target_direction": "down",
        "market_effect": "bullish",
        "horizon": "1D-1W",
        "strength": 0.8,
        "confidence": 0.8,
        "driver": "政策利率路径下修",
        "model_name": "mock-factor-extractor",
        "prompt_version": "factor-extract-v1",
        "evidence_ids": [evidence_id],
        "event_time": "2024-09-18 14:00:00",
        "available_at": "2024-09-18 14:00:00",
    }
    extraction = repo.create_candidate_from_event(extraction_payload)
    factor_id = int(extraction["factor_id"])
    decision = {
        "outcome": "approved",
        "reason": "官方决定证据充分，公共货币政策语义可复用",
        "namespace": "public",
        "standard_name": "美联储政策利率下调",
        "category": "POLICY",
        "asset_scope": "ust",
        "evidence_ids": [evidence_id],
    }
    review = repo.save_review(
        factor_id,
        int(extraction["id"]),
        isolated_input=build_review_input(extraction_payload),
        decision=decision,
        program_checks={"passed": True, "duplicate": False},
        reviewer_model="mock-independent-reviewer",
        prompt_version="factor-review-v1",
    )
    assert review["review_status"] == "approved"

    applications = [
        ("ust", "UST_10Y", "yield", "1D-1W"),
        ("cgb", "CGB_10Y", "yield", "1D-1W"),
        ("credit", "CREDIT_ALL_3Y", "credit_spread", "1M-3M"),
        ("futures", "T_MAIN", "futures_price", "1D-5D"),
    ]
    for asset, instrument, metric, horizon in applications:
        repo.upsert_application(
            factor_id,
            {
                "asset_scope": asset,
                "instrument_id": instrument,
                "target_metric": metric,
                "horizon": horizon,
                "application_status": "insufficient_evidence" if asset != "ust" else "eligible",
                "research_eligible": True,
                "validation_eligible": False,
                "forecast_eligible": False,
                "strategy_eligible": False,
                "limitations": ["尚未完成真实模型与历史统计验证"],
                "evidence_ids": [evidence_id],
                "updated_by": "integration-test",
            },
        )

    detail = repo.get_factor(factor_id)
    assert detail is not None
    assert detail["status"] == "active"
    assert {item["asset_scope"] for item in detail["applications"]} == {"cgb", "credit", "futures", "ust"}
    assert detail["events"][0]["event_id"] == event_id
    assert detail["events"][0]["evidence"][0]["id"] == evidence_id
    assert detail["aliases"][0]["alias_text"] == "美联储降息"
    assert detail["historical_effectiveness"] == []

    listed = repo.list_factors(asset_scope="credit", scope_type="public")
    item = next(item for item in listed if item["id"] == f"r-{factor_id}")
    assert item["asset_scopes"] == ["cgb", "credit", "futures", "ust"]

    evaluation_payload = {
        "result_type": "event_study",
        "asset_scope": "ust",
        "instrument_id": "UST_10Y",
        "target_metric": "yield",
        "horizon": "1D-1W",
        "sample_start": "2020-01-01 00:00:00",
        "sample_end": "2024-09-18 14:00:00",
        "sample_count": 3,
        "average_move": -4.25,
        "median_move": -3.75,
        "hit_rate": 2 / 3,
        "hit_rate_denominator": 3,
        "exclusion_reasons": {"duplicate_event_family": 1},
        "sample_ids": ["fomc-1", "fomc-2", "fomc-3"],
        "data_snapshot_ids": ["market:test-v1"],
        "eligibility_state": "exploratory",
        "calculation_version": "p4-event-study-v1",
        "limitations": ["测试库确定性夹具，不是正式金融结论"],
        "metadata": {"contains_unverified_model_output": False},
    }
    first = repo.upsert_signal_evaluation(factor_id, evaluation_payload)
    second = repo.upsert_signal_evaluation(factor_id, evaluation_payload)

    assert first["id"] == second["id"]
    assert second["metadata_json"]["median_move"] == -3.75
    assert second["metadata_json"]["sample_ids"] == ["fomc-1", "fomc-2", "fomc-3"]
    detail = repo.get_factor(factor_id)
    assert detail is not None
    assert detail["historical_effectiveness"][0]["eligibility_state"] == "exploratory"

