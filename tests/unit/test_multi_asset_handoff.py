"""B06真实路由再生成和关键业务断言；不代表页面验收。"""

from __future__ import annotations

import json
import os
import socket
from pathlib import Path

import pytest

from scripts.export_multi_asset_handoff import (
    artifacts,
    build_contract_app,
    exported_schema,
    find_refs,
    json_text,
    operation_for,
    resolve_ref,
    write_or_check,
)

PACKAGE = Path(__file__).resolve().parents[2] / "docs/多资产投研/B06"


def load(name):
    return json.loads((PACKAGE / name).read_text(encoding="utf-8"))


def cases():
    return {case["id"]: case for case in load("mock-cases.json")["cases"]}


async def test_handoff_regenerates_without_source_or_schema_drift():
    from backend.auth import dependencies as auth
    from backend.research.platform_readiness import ASSET_FLAGS, FEATURE_FLAGS
    from backend.research.source_reader import UnifiedSourceReader

    init, verify, connect = (
        UnifiedSourceReader.__init__,
        auth.verify_jwt_token,
        socket.socket.connect,
    )
    flag_names = [name for name, _ in (*ASSET_FLAGS.values(), *FEATURE_FLAGS.values())]
    original_flags = {name: os.environ.get(name) for name in flag_names}
    generated = await artifacts()
    assert UnifiedSourceReader.__init__ is init
    assert auth.verify_jwt_token is verify
    assert socket.socket.connect is connect
    assert all(os.environ.get(name) == value for name, value in original_flags.items())
    assert write_or_check(generated, PACKAGE, check=True) == []
    assert all(case["synthetic"] for case in json.loads(generated["mock-cases.json"])["cases"])


def test_schema_is_from_actual_routes_and_all_refs_resolve():
    schema = load("openapi.json")
    assert schema == exported_schema(build_contract_app())
    for ref in find_refs(schema):
        assert resolve_ref(schema, ref)
    manifest = load("manifest.json")
    assert not manifest["operations_without_mocks"]
    assert manifest["response_schema_gaps"]
    for case in cases().values():
        operation_for(schema, case["request"]["method"], case["request"]["path"])


def test_examples_do_not_invent_ohlc_or_replace_zero_or_mix_versions():
    data = cases()
    full = data["futures-normal"]["response"]["body"]["data"]
    assert len(full["bars"]) == 2 and full["bars"][0]["contract"] == "T2703"
    for name in ("futures-incomplete", "futures-mixed_version"):
        chart = data[name]["response"]["body"]["data"]
        assert chart["state"] == "insufficient_data" and chart["bars"] == []
    gap = data["futures-gap"]["response"]["body"]["data"]
    assert len(gap["bars"]) == 1 and gap["rejected_day_count"] == 1
    assert data["panel-zero"]["response"]["body"]["data"]["market"]["latest_value"] == 0
    assert data["customer-timeout"]["response"]["body"]["data"]["state"] == "timeout"
    assert data["customer-timeout"]["source_reads"] == {"customer": 1, "snapshot": 0}
    assert data["panel-timeout"]["response"]["body"]["data"]["market"]["latest_value"] is None
    assert data["coverage"]["source_reads"] == {"snapshot": 1, "customer": 0}
    assert len(data["coverage"]["response"]["body"]["data"]["items"]) == 16


def test_examples_preserve_pin_and_never_grant_risk_or_backtest_qualification():
    data = cases()
    version = data["source-preview"]["response"]["body"]["data"]["source_binding"]["data_version"]
    forecast = data["forecast-source"]["response"]["body"]["data"]
    risk = data["risk-source"]["response"]["body"]["data"]
    backtest = data["backtest-source"]["response"]["body"]["data"]
    assert forecast["dataset"]["market_data_version"] == version
    assert risk["source_bindings"]["b06-position"]["data_version"] == version
    assert backtest["source_binding"]["data_version"] == version
    assert data["source-409"]["response"]["status"] == 409
    assert forecast["formal_qualification"] is False
    assert risk["formal_eligible"] is False and all(row["value"] is None for row in risk["results"])
    assert backtest["formal_status"] == "blocked" and backtest["formal_result"] is False
    assert data["risk-nonowner"]["source_reads"] == {"snapshot": 0, "customer": 0}
    for name in ("gate-event-study", "gate-factor-study", "gate-forecast-admission"):
        assert data[name]["response"]["status"] == 422
        assert "场景注入" in data[name]["setup"]["note"]


def test_public_examples_have_no_diagnostics_and_keep_auth_distinctions():
    forbidden = {
        "source_version",
        "data_snapshot_id",
        "evidence",
        "components",
        "auth_mode",
        "history",
        "issues",
        "traceback",
    }

    def check(value):
        if isinstance(value, dict):
            assert not forbidden.intersection(value)
            for child in value.values():
                check(child)
        elif isinstance(value, list):
            for child in value:
                check(child)

    data = cases()
    for name, case in data.items():
        if name.startswith("panel-") or name.startswith("coverage") or name == "visitor-read":
            check(case["response"]["body"])
    assert data["auth-401"]["response"]["status"] == 401
    assert data["auth-403"]["response"]["status"] == data["admin-403"]["response"]["status"] == 403
    assert data["visitor-read"]["response"]["status"] == 200
    assert data["panel-disabled"]["source_reads"] == {"snapshot": 0, "customer": 0}
    assert isinstance(data["panel-422"]["response"]["body"]["detail"], str)
    assert isinstance(data["chart-422"]["response"]["body"]["detail"], list)


def test_matrix_flags_runtime_schema_differences_and_no_page_claims():
    matrix = {row["case_id"]: row for row in load("error-matrix.json")["rows"]}
    assert matrix["panel-422"]["detail_shape"] == "string"
    assert matrix["chart-422"]["detail_shape"] == "array"
    assert matrix["gate-event-study"]["schema_caveat"]
    assert matrix["auth-401"]["schema_caveat"]
    manifest = load("manifest.json")
    assert manifest["page_acceptance"] == {
        "status": "pending_frontend",
        "screenshots": [],
        "browsers_tested": [],
    }
    assert manifest["production_acceptance"] == "not_performed"


def test_check_uses_source_hashes_not_next_commit_hash(tmp_path):
    manifest = {
        "baseline_commit": "previous-export-head",
        "input_hashes": {"source": "same-content"},
    }
    files = {"manifest.json": json_text(manifest), "openapi.json": "{}\n"}
    write_or_check(files, tmp_path)
    files["manifest.json"] = json_text({**manifest, "baseline_commit": "next-commit"})
    assert write_or_check(files, tmp_path, check=True) == []
    files["manifest.json"] = json_text({**manifest, "input_hashes": {"source": "changed"}})
    assert write_or_check(files, tmp_path, check=True) == ["manifest.json"]
    assert (
        json.loads((tmp_path / "manifest.json").read_text())["baseline_commit"]
        == "previous-export-head"
    )


def test_unknown_operation_and_external_ref_are_not_silently_accepted():
    with pytest.raises(AssertionError):
        operation_for(load("openapi.json"), "GET", "/not-a-contract")
    with pytest.raises(AssertionError):
        resolve_ref({}, "https://not-loaded.invalid/schema")
