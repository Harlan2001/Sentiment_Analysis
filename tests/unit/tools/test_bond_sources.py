"""用本地工作簿及模拟响应验证国债、信用债、期货和美债取数边界。"""

import io
import sys
from datetime import date
from unittest.mock import Mock

import pandas as pd
import pytest
import requests

from backend.common import db_yield
from backend.tools import (
    bond_downloader,
    credit_curve_source,
    futures_source,
    market_sync,
    treasury_source,
)


@pytest.fixture
def download(tmp_path, monkeypatch):
    buffer = io.BytesIO()
    pd.DataFrame(
        {
            "日期": ["2026-01-01", "2026-01-02"],
            "中债5年(%)": [1.5, 2],
            "信用曲线15年(%)": [2.54321, "无报价"],
        }
    ).to_excel(buffer, index=False)
    response = Mock(content=buffer.getvalue())
    fetch = Mock(return_value=response)
    monkeypatch.setattr(requests, "get", fetch)
    monkeypatch.setattr(bond_downloader, "get_requests_proxies", lambda: None)
    monkeypatch.setattr(credit_curve_source, "DATA_DIR", tmp_path)
    return fetch


def test_credit_curve_uses_full_term_and_limits_history(download):
    rows = credit_curve_source.fetch_credit_curve(400, end_date=date(2026, 1, 2))
    assert rows == [
        {"trade_date": "2026-01-01", "term": "5Y", "value": 1.5},
        {"trade_date": "2026-01-01", "term": "15Y", "value": 2.5432},
        {"trade_date": "2026-01-02", "term": "5Y", "value": 2.0},
    ]
    params = download.call_args.kwargs["params"]
    assert (params["startDate"], params["endDate"]) == ("2025-01-03", "2026-01-02")
    assert params["nameType"] == params["qxmc"] == "2"


def test_market_sync_imports_only_government_tenors(download, tmp_path, monkeypatch):
    output = tmp_path / "GovernmentBonds.xlsx"
    monkeypatch.setattr(market_sync, "BOND_XLSX", output)
    write = Mock(return_value=1)
    monkeypatch.setattr(db_yield, "execute_batch", write)
    source = Mock()
    source.from_environment.return_value.latest_date.return_value = date(2026, 1, 2)
    monkeypatch.setattr(market_sync, "MarketObservationRepository", source)
    result = market_sync.sync_cn_gov_bond(date(2026, 1, 2), 2, 0)
    assert result["fetched"] == 2 and result["inserted"] == 1
    assert result["details"]["downloaded_file"] == output.name
    assert write.call_args.args[1] == [("2026-01-01", "5Y", 1.5), ("2026-01-02", "5Y", 2.0)]
    params = download.call_args.kwargs["params"]
    assert params["startDate"] == "2026-01-01" and params["nameType"] == "1"


def test_download_failure_keeps_previous_workbook(download, tmp_path):
    output = tmp_path / "CreditBonds.xlsx"
    output.write_bytes(b"old")
    download.return_value.content = b"<html>Unavailable</html>"
    with pytest.raises(credit_curve_source.CreditCurveError, match="Excel"):
        credit_curve_source.fetch_credit_curve()
    assert output.read_bytes() == b"old"
    download.side_effect = requests.Timeout("test")
    with pytest.raises(credit_curve_source.CreditCurveError, match="下载失败"):
        credit_curve_source.fetch_credit_curve()
    assert output.read_bytes() == b"old"


@pytest.mark.parametrize("days", [0, 366])
def test_invalid_range_skips_network(download, days):
    with pytest.raises(ValueError, match="365"):
        bond_downloader.update_yield_data(days=days)
    download.assert_not_called()


def test_deploy_command_keeps_excel_path_option(monkeypatch, tmp_path):
    run = Mock(return_value={"parsed": 1, "inserted": 1})
    monkeypatch.setattr(bond_downloader, "update_yield_data", run)
    monkeypatch.setattr("backend.common.logging_config.setup_logging", Mock())
    target = str(tmp_path / "GovernmentBonds.xlsx")
    monkeypatch.setattr(sys, "argv", ["bond_downloader", "--excel-path", target])
    bond_downloader.main()
    run.assert_called_once_with(
        excel_path=target, days=365, gjqx="0", locale="zh_CN", name_type="1"
    )


def test_position_rows_skip_headers_and_short_records():
    table = "分组\n列名\n无效行\n20261021,T2612,1,甲,50,2,乙,40,3,丙,30,4\n"
    [row] = futures_source.parse_position_csv(table.encode("gbk"), "T")
    assert (row["trade_date"], row["contract"], row["volume"]) == ("2026-10-21", "T2612", 50)
    assert futures_source.parse_position_csv(b"", "T") == []


def test_network_errors_keep_source_and_do_not_mask_programming_errors(monkeypatch):
    fetch = Mock(side_effect=requests.Timeout("test timeout"))
    monkeypatch.setattr(requests, "get", fetch)
    with pytest.raises(treasury_source.TreasurySourceError, match="test timeout"):
        treasury_source.fetch_treasury_yields(2026)
    with pytest.raises(futures_source.FuturesSourceError, match="test timeout"):
        futures_source.fetch_positions(date(2026, 1, 2), ("T",))
    fetch.side_effect = TypeError("invalid argument")
    with pytest.raises(TypeError, match="invalid argument"):
        treasury_source.fetch_treasury_yields(2026)
