from __future__ import annotations

import json

import pytest

from backend.event_analysis.service import run_event_analysis


class FakeRepository:
    def __init__(self):
        self.completed = None

    def get_task(self, task_id):
        return {"id": task_id, "news_id": 99, "owner_username": "admin", "requested_model": "glm"}

    def get_news(self, news_id):
        return {
            "id": news_id,
            "title": "美联储维持利率不变并强调通胀风险",
            "content": "委员会维持政策利率不变，并表示仍需更多通胀回落证据。",
            "pub_time": "2026-11-30T09:00:00",
            "source": "official-news",
            "url": "https://example.test/news/99",
        }

    def upsert_news_evidence(self, news):
        return {
            "id": 7,
            "title": news["title"],
            "excerpt": news["content"],
            "available_at": news["pub_time"],
        }

    def upsert_event(self, **kwargs):
        return {"id": 11, **kwargs}

    def link_evidence(self, *args, **kwargs):
        return None

    def complete_task(self, task_id, **kwargs):
        self.completed = {"task_id": task_id, **kwargs}


def _impact(metric, direction, effect, instrument="ALL"):
    return {
        "impacts": [
            {
                "instrument_id": instrument,
                "target_metric": metric,
                "target_direction": direction,
                "market_effect": effect,
                "analysis_state": "impact_identified",
                "horizon": "short",
                "strength": 0.6,
                "confidence": 0.7,
                "reason": "证据表明政策预期变化",
                "transmission_path": ["政策预期", "利率"],
                "decomposition": {},
                "invalidations": ["后续数据反转"],
                "evidence_refs": ["E7"],
            }
        ]
    }


def test_four_assets_are_isolated_and_saved_with_evidence():
    repo = FakeRepository()
    responses = iter(
        [
            {
                "canonical_title": "美联储维持政策利率不变",
                "event_type": "central_bank_decision",
                "fact_state": "fact",
                "summary": "美联储维持利率不变并强调通胀风险。",
                "event_time": "2026-11-30T09:00:00",
                "event_time_precision": "minute",
                "family_title": "美联储政策利率决定",
                "is_material_update": False,
            },
            _impact("yield", "down", "bullish", "10Y"),
            # 信用债故意违反确定性规则；只有这一资产应记为 analysis_failed。
            _impact("credit_spread", "up", "bullish"),
            _impact("futures_price", "up", "bullish", "T"),
            _impact("yield", "up", "bearish", "2Y"),
        ]
    )

    call_kwargs = []
    call_messages = []

    def fake_llm(messages, **kwargs):
        call_messages.append(messages)
        call_kwargs.append(kwargs)
        return json.dumps(next(responses), ensure_ascii=False)

    stages = []
    run_event_analysis(
        3,
        "admin",
        lease_token="lease",
        run_id=8,
        repository=repo,
        llm_caller=fake_llm,
        stage_callback=lambda stage, message: stages.append(stage),
    )

    assert repo.completed is not None
    impacts = repo.completed["impacts"]
    assert [item["asset_scope"] for item in impacts] == ["cgb", "credit", "futures", "ust"]
    assert impacts[0]["evidence_ids"] == [7]
    assert impacts[1]["analysis_state"] == "analysis_failed"
    assert impacts[2]["analysis_state"] == "impact_identified"
    assert impacts[3]["instrument_id"] == "2Y"
    assert stages[-1] == "saving"
    assert len(call_kwargs) == 5
    assert all(item["max_tokens"] == 2000 for item in call_kwargs)
    assert all(item["response_format"] == {"type": "json_object"} for item in call_kwargs)
    assert all(item["extra_body"] == {"enable_thinking": False} for item in call_kwargs)
    assert all("不得返回对象数组" in item[1]["content"] for item in call_messages[1:])
    assert all("只有境外央行" in item[0]["content"] for item in call_messages[1:4])


def test_all_asset_failures_raise_instead_of_completing():
    repo = FakeRepository()
    invalid_impact = _impact("yield", "down", "bullish")
    invalid_impact["impacts"][0]["strength"] = "moderate"
    responses = iter(
        [
            {
                "canonical_title": "美联储维持政策利率不变",
                "event_type": "central_bank_decision",
                "fact_state": "fact",
                "summary": "美联储维持利率不变。",
                "event_time": "2026-11-30T09:00:00",
                "event_time_precision": "minute",
                "family_title": "美联储政策利率决定",
                "is_material_update": False,
            },
            invalid_impact,
            invalid_impact,
            invalid_impact,
            invalid_impact,
        ]
    )

    def fake_llm(messages, **kwargs):
        return json.dumps(next(responses), ensure_ascii=False)

    with pytest.raises(RuntimeError, match="四资产影响分析全部失败"):
        run_event_analysis(
            3,
            "admin",
            lease_token="lease",
            run_id=8,
            repository=repo,
            llm_caller=fake_llm,
        )

    assert repo.completed is None
