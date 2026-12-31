"""共用中债曲线表格下载入口，并提供部署任务调用的国债收益率增量导入命令。"""

import argparse
import logging
from datetime import date, timedelta
from pathlib import Path

import requests

from backend.common.db_yield import import_yield_data_from_excel
from backend.config.config import BOND_XLSX, get_requests_proxies

logger = logging.getLogger(__name__)
_ENDPOINT = "https://yield.chinabond.com.cn/cbweb-czb-web/czb/historyDown"
MAX_WINDOW_DAYS = 365


def download_history_excel(
    end_date: date,
    days: int,
    output_path: str | Path,
    *,
    name_type: str,
    gjqx: str = "0",
    locale: str = "zh_CN",
) -> Path:
    """下载包含截止日的连续自然日区间。中债用类型 1 表示国债、类型 2 表示中短期票据。"""
    if not 1 <= days <= MAX_WINDOW_DAYS:
        raise ValueError("中债下载区间必须为 1 到 365 天")
    params = {
        "startDate": (end_date - timedelta(days=days - 1)).isoformat(),
        "endDate": end_date.isoformat(),
        "gjqx": gjqx,
        "locale": locale,
        "nameType": name_type,
        "qxmc": name_type,
    }
    response = requests.get(_ENDPOINT, params=params, timeout=60, proxies=get_requests_proxies())
    response.raise_for_status()
    # 服务有时以成功状态返回错误网页，先检查工作簿文件头，避免覆盖已有表格。
    if not response.content.startswith(b"PK"):
        raise ValueError("中债未返回有效的 Excel 工作簿")
    path = Path(output_path).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    logger.info("中债曲线已下载至 %s，共 %d 字节", path, len(response.content))
    return path


def update_yield_data(
    excel_path: str | Path = BOND_XLSX,
    days: int = MAX_WINDOW_DAYS,
    gjqx: str = "0",
    locale: str = "zh_CN",
    name_type: str = "1",
    *,
    as_of: date | None = None,
) -> dict[str, int]:
    """部署命令和行情同步共用同一导入流程，只有写入有效记录时才需要数据库连接。"""
    path = download_history_excel(
        as_of or date.today(), days, excel_path, name_type=name_type, gjqx=gjqx, locale=locale
    )
    return import_yield_data_from_excel(path)


def main():
    """沿用部署任务的命令行参数，下载指定曲线并记录导入行数。"""
    from backend.common.logging_config import setup_logging

    parser = argparse.ArgumentParser(description="下载中债收益率表格并增量导入数据库。")
    parser.add_argument("--excel-path", default=str(BOND_XLSX), help="本地工作簿路径")
    parser.add_argument("--days", type=int, default=MAX_WINDOW_DAYS, help="含今天在内的自然日数")
    parser.add_argument("--gjqx", default="0", help="中债期限选择参数")
    parser.add_argument("--locale", default="zh_CN", help="下载表格使用的语言")
    parser.add_argument("--name-type", default="1", help="中债曲线类型")
    args = parser.parse_args()
    setup_logging()
    stats = update_yield_data(**vars(args))
    logger.info("收益率同步完成，已解析 %d 条，新增 %d 条", stats["parsed"], stats["inserted"])


if __name__ == "__main__":
    main()
