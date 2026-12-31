"""解析研报 PDF 的正文、展示文本和元数据，返回带页码的图表供调用方存储。"""

from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

import pymupdf

from backend.research_report.constants import (
    FIGURE_MAX_PER_REPORT,
    FIGURE_MIN_BYTES,
    INDUSTRY_KEYWORDS,
    INST_ALIAS_MAP,
    INST_SHORT_MAP,
    KNOWN_INSTITUTIONS,
)

logger = logging.getLogger(__name__)

# 预编译正则 — 消除循环内重复编译

_RE_DISPLAY_SKIP = re.compile(
    r"^(?:"
    r"(?:请务必阅读|敬请参阅).*(?:免责|声明)"
    r"|研究所$"
    r"|\d+\s*/\s*\d+$"
    r"|.*分析师[：:]"
    r"|执业证书"
    r"|联系人[：:]"
    r"|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}$"
    r"|[A-Za-z0-9._%+-]+＠[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}$"
    r"|[a-z]{3,12}$"
    r"|＠[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}$"
    r"|S\d{9,}$"
    r"|扫码"
    r"|行业走势$"
    r"|相关研究$"
    r"|投资评级"
    r"|盈利预测"
    r"|市场数据$"
    r"|基础数据$"
    r"|股价走势$"
    r"|收盘价"
    r"|一年最低"
    r"|市净率"
    r"|流通A股"
    r"|总市值"
    r"|每股净资产"
    r"|资产负债率"
    r"|总股本"
    r"|内容目录$|图表目录$"
    r"|\d+[\.\、\s].*\.{3,}"
    r"|图\d+[：:]"
    r"|表\d+[：:]"
    r"|[─━\-]+$"
    r"|\s*[-+]*\s*\d+\.?\d*%\s*$"
    r"|(?:增持|买入|中性|减持|卖出|强于大市|弱于大市|跑赢|跑输)\s*[（(].*[）)]$"
    r"|（注：.*）$"
    r"|行业.*(?:周报|深度|研究|跟踪)$|公司.*(?:点评|深度)$"
    r"|[\-+]?\d+\.?\d*%\s+[\-+]?\d+\.?\d*%"
    r")"
)

_RE_DISPLAY_SKIP2 = re.compile(
    r"^(?:"
    r"\d+年\d"
    r"|\d{2,4}[/\-\.]\d{1,2}[/\-\.]\d{1,2}\s+"
    r"|\d{4}[A-Z]\s+\d{4}[A-Z]"
    r"|金属材料组$"
    r"|[一-鿿]{2,6}[组部处室]$"
    r")"
)

_RE_STOP = re.compile(
    r"^(?:"
    r"(?:内容|图表|图|表)\s*目录\s*$"
    r"|[一二三四五六七八九十]、\s*\S.*\.{3,}"
    r"|\d+[\.\、\s]\s*\S.*\.{3,}"
    r"|◼?\s*风险提示[：:]"
    r")"
)

_RE_SECTION_HEADER = re.compile(r"^(?:[一二三四五六七八九十]+[、．.]|(?:\d+[\.\、])\s*\S|◼\s*)")

_RE_TITLE_SKIP = re.compile(
    r"^(?:"
    r"证券研究报告|研究所|\d+\s*/\s*\d+$"
    r"|请务必阅读.*免责|敬请参阅.*声明"
    r"|[（(]\d{6}[）)]$"
    r"|\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日$"
    r"|证券分析师|执业证书|联系人[：:]"
    r"|[A-Za-z0-9._%+-]+[@＠][A-Za-z0-9.-]+\.[A-Z|a-z]{2,}$"
    r"|[A-Z]{2}\d{6}|S\d{9,}|[a-z]{3,12}$"
    r"|扫码|行业走势|相关研究|投资评级|盈利预测"
    r"|市场数据|基础数据|股价走势"
    r"|收盘价|一年最低|市净率|流通A股|总市值|每股净资产|资产负债率|总股本"
    r"|^[\d]{2,4}[年/\.\-]"
    r"|^[-+]*\s*\d+\.?\d*"
    r"|^[A-Z].*"
    r")"
)

# 补充检查：行中包含研究所关键词也应过滤（不在^(?:...)锚定内）
_RE_TITLE_SKIP2 = re.compile(r"研究所")

_RE_DATE_YMD = re.compile(r"-(\d{2})(\d{2})(\d{2})(?=[\.\-]|$)")
_RE_DATE_FULL = re.compile(r"-(\d{4})(\d{2})(\d{2})(?=[\.\-]|$)")
_RE_DATE_CN = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")

_RE_SYMBOL_DOT = re.compile(r"(\d{6})\.(SH|SZ)", re.IGNORECASE)
_RE_SYMBOL_SH = re.compile(r"([Ss][Hh]\d{6})|([Ss][Zz]\d{6})")
_RE_SYMBOL_BRACKET = re.compile(r"（(\d{6})）")

_RE_ANALYST1 = re.compile(r"证券分析师\s+([^\s（(]{2,4})")
_RE_ANALYST2 = re.compile(r"分析师[：:]\s*([^\s（(]{2,4})")

_RE_FIGURE_CAPTION = re.compile(r"(?:图|图表|Figure|Fig\.?)\s*\d+[：:]\s*(.+?)(?:\n|$)")
_RE_CHART_CAPTION = re.compile(r"(?:图|图表|Figure)\s*\d+[：:]")

_RE_TRUNCATED = re.compile(r"(?:.{0,4}[如一二是]|[^》】）\)\]\s。！？…\.\,\;\:\!\?\-—‐-―])$")
_RE_HASH = re.compile(r"^[a-f0-9]{12,16}$")
_RE_IDX_PREFIX = re.compile(r"^\d{1,3}-")
_RE_PDF_EXT = re.compile(r"\.pdf$", re.IGNORECASE)

# 常量
_DPI_RENDER = 150
_MERGE_MARGIN = 20
_MIN_TITLE_CJK = 6
_MIN_DISPLAY_LINE = 4
_DISPLAY_MAX_CHARS = 2500
_VECTOR_MIN_BYTES = 5000
_PAGE_RENDER_MIN_BYTES = 20000
_DRAWING_THRESHOLD = 30
_BRACKET_INST = re.compile(r"【(.+?)】")


# 工具函数


def compute_file_hash(pdf_path: Path) -> str:
    sha256 = hashlib.sha256()
    with open(pdf_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()[:16]


def normalize_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    return text.strip()


def _is_table_row(line: str) -> bool:
    n = len(line)
    if n == 0:
        return True
    return sum(1 for c in line if c.isdigit() or c in ".-/%% \t") / n > 0.55


def _cjk_count(s: str) -> int:
    return sum(1 for c in s if "一" <= c <= "鿿")


# 文本清洗


def clean_display_text(full_text: str, max_chars: int = _DISPLAY_MAX_CHARS) -> str:
    """清洗研报正文用于前端展示：去页眉页脚，截断到摘要结束位置"""
    cleaned = []
    for line in full_text.split("\n"):
        stripped = line.strip()
        if not stripped:
            cleaned.append("")
            continue
        if _RE_STOP.search(stripped):
            break
        if len(stripped) < _MIN_DISPLAY_LINE:
            continue
        if _RE_DISPLAY_SKIP.search(stripped) or _RE_DISPLAY_SKIP2.search(stripped):
            continue
        if _is_table_row(stripped):
            continue
        cleaned.append(stripped)

    paragraphs = []
    buf = []
    for line in cleaned:
        if line == "":
            if buf:
                paragraphs.append(" ".join(buf))
                buf = []
        elif _RE_SECTION_HEADER.match(line):
            if buf:
                paragraphs.append(" ".join(buf))
            buf = [line]
        else:
            buf.append(line)
    if buf:
        paragraphs.append(" ".join(buf))

    text = "\n\n".join(paragraphs)
    if len(text) > max_chars:
        text = text[:max_chars].rsplit("\n\n", 1)[0] + "\n\n…"
    return text


# 标题/元数据解析


def _extract_title(raw_title: str, filename: str) -> str:
    title = raw_title.strip()
    if _RE_HASH.match(title):
        title = filename
    title = _RE_PDF_EXT.sub("", title)
    title = _RE_IDX_PREFIX.sub("", title)
    return title[:512]


def _extract_title_from_text(text: str) -> str | None:
    """在开头三十行中筛选标题，主标题较短且下一行长度合适时拼接副标题。"""
    candidates = []
    for line in text.split("\n")[:30]:
        line = line.strip()
        if not line or len(line) < 6:
            continue
        if _RE_TITLE_SKIP.search(line) or _RE_TITLE_SKIP2.search(line):
            continue
        if _cjk_count(line) >= _MIN_TITLE_CJK and len(line) <= 100:
            candidates.append(line)
    if not candidates:
        return None
    main = candidates[0]
    if len(candidates) > 1 and 20 <= len(candidates[1]) <= 80 and len(main) <= 40:
        main = f"{main}：{candidates[1]}"
    return main[:256]


def _parse_metadata_from_title(title: str) -> dict:
    """从文件标题识别发布机构、行业和发布日期，优先匹配已知机构名称。"""
    result = {"institution": None, "industry": [], "publish_date": None}
    for inst in KNOWN_INSTITUTIONS:
        if inst in title:
            result["institution"] = inst
            break
    if not result["institution"]:
        m = _BRACKET_INST.search(title)
        if m:
            sn = m.group(1)
            for inst in KNOWN_INSTITUTIONS:
                if sn in inst or inst in sn:
                    result["institution"] = inst
                    break
    if not result["institution"]:
        for short, full in INST_SHORT_MAP.items():
            if short in title[:30]:
                result["institution"] = full
                break
    for kw, industry in INDUSTRY_KEYWORDS.items():
        if kw in title and industry not in result["industry"]:
            result["industry"].append(industry)
    for pattern, fmt in [
        (_RE_DATE_YMD, "YYMMDD"),
        (_RE_DATE_FULL, "YYYYMMDD"),
        (_RE_DATE_CN, "CN"),
    ]:
        m = pattern.search(title)
        if m:
            if fmt == "YYMMDD":
                y = int("20" + m.group(1))
            else:
                y = int(m.group(1))
            try:
                result["publish_date"] = date(y, int(m.group(2)), int(m.group(3)))
            except ValueError:
                pass
            break
    return result


def _extract_meta_from_text(text: str) -> dict:
    """在研报正文片段内查找机构别名、分析师和发布日期，补充标题缺少的元数据。"""
    snippet = text[:1000]
    result = {"institution": None, "publish_date": None, "analyst": [], "industry": []}

    for alias, full in INST_ALIAS_MAP.items():
        if alias in snippet:
            result["institution"] = full
            break
    if not result["institution"]:
        for inst in KNOWN_INSTITUTIONS:
            if inst in snippet:
                result["institution"] = inst
                break
    if not result["institution"]:
        m = re.search(r"([一-鿿]{2,6}证券(?:研究所|股份有限公司)?)", snippet)
        if m:
            result["institution"] = m.group(1).replace("研究所", "").replace("股份有限公司", "")

    if m := _RE_DATE_CN.search(snippet):
        try:
            result["publish_date"] = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    for m in _RE_ANALYST1.finditer(snippet):
        result["analyst"].append(m.group(1))
    for m in _RE_ANALYST2.finditer(snippet):
        name = m.group(1)
        if name not in result["analyst"]:
            result["analyst"].append(name)
    # 国金格式：扩大搜索范围到前5000字
    if not result["analyst"]:
        for m in _RE_ANALYST2.finditer(text[:5000]):
            name = m.group(1)
            if name not in result["analyst"]:
                result["analyst"].append(name)

    result["industry"] = _extract_industries(text, 1000)
    return result


def _extract_industries(text: str, max_chars: int) -> list[str]:
    """按行业关键词从正文前 max_chars 字符中提取行业列表（去重保序）。"""
    snippet = text[:max_chars]
    return list(dict.fromkeys(ind for kw, ind in INDUSTRY_KEYWORDS.items() if kw in snippet))


def _extract_symbols(text: str) -> list[str]:
    """优先保留带交易所标识的代码，再补括号内的纯数字代码，每种格式按出现顺序去重。"""
    symbols = {}
    for pattern, group in ((_RE_SYMBOL_DOT, 0), (_RE_SYMBOL_SH, 0), (_RE_SYMBOL_BRACKET, 1)):
        for match in pattern.finditer(text):
            symbols[match.group(group).upper()] = None
            if len(symbols) == 30:
                return list(symbols)
    return list(symbols)


def _infer_figure_type(w: int, h: int, size_kb: int) -> str:
    ratio = w / max(h, 1)
    if w < 100 or h < 100 or ratio > 6:
        return "decorative"
    if ratio > 1.3 or size_kb > 30:
        return "chart"
    if 0.8 < ratio < 1.3 and size_kb < 20:
        return "decorative"
    return "image"


def _page_images(
    page: pymupdf.Page, text: str, seen_xrefs: set[int]
) -> Iterator[tuple[bytes, int, int]]:
    """依次提取内嵌图片、局部截图和纯矢量图表，单张损坏时继续处理本页。"""
    for xref, *_ in page.get_images(full=True):
        if xref in seen_xrefs:
            continue
        seen_xrefs.add(xref)
        try:
            pix = pymupdf.Pixmap(page.parent, xref)
            if pix.n >= 5:
                pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
            data = pix.tobytes("png")
        except Exception:
            logger.warning(
                "内嵌图片提取失败，页码 %d，图片编号 %d", page.number + 1, xref, exc_info=True
            )
            continue
        if len(data) >= FIGURE_MIN_BYTES:
            yield data, pix.width, pix.height

    # 裁剪只需要尺寸和边界框，避免再次读取每张图片的二进制内容。
    blocks = page.get_image_info()
    page_w, page_h = page.rect.width, page.rect.height
    for block in blocks:
        w, h = block["width"], block["height"]
        if w < 150 or h < 150 or w / h > 6 or w > page_w * 0.95 or h > page_h * 0.95:
            continue
        margin = min(_MERGE_MARGIN, (page_w - w) / 2, (page_h - h) / 2)
        x0, y0, x1, y1 = block["bbox"]
        clip = pymupdf.Rect(
            max(0, x0 - margin),
            max(0, y0 - margin),
            min(page_w, x1 + margin),
            min(page_h, y1 + margin * 2),
        )
        try:
            data = page.get_pixmap(clip=clip, dpi=_DPI_RENDER).tobytes("png")
        except Exception:
            logger.debug("局部图表渲染失败，页码 %d", page.number + 1, exc_info=True)
            continue
        if len(data) >= _VECTOR_MIN_BYTES:
            yield data, int(clip.width), int(clip.height)

    # 仅在有图注且没有大幅位图时检查矢量路径，避免对普通文字页执行昂贵的绘图分析。
    if not _RE_CHART_CAPTION.search(text) or any(
        block["width"] > 150 and block["height"] > 150 for block in blocks
    ):
        return
    if len(page.get_drawings()) < _DRAWING_THRESHOLD:
        return
    try:
        data = page.get_pixmap(dpi=_DPI_RENDER).tobytes("png")
    except Exception:
        logger.debug("整页渲染失败，页码 %d", page.number + 1, exc_info=True)
        return
    if len(data) >= _PAGE_RENDER_MIN_BYTES:
        yield data, int(page_w * _DPI_RENDER / 72), int(page_h * _DPI_RENDER / 72)


def _extract_images(doc: pymupdf.Document, page_texts: list[str]) -> list[dict]:
    """跨页按图片引用和内容去重，同页按提取顺序分配图注，重复图片不占用图注。"""
    seen_xrefs: set[int] = set()
    seen_md5: set[bytes] = set()
    figures = []
    for page_idx, (page, text) in enumerate(zip(doc, page_texts, strict=True), start=1):
        captions = iter(_RE_FIGURE_CAPTION.findall(text))
        for data, width, height in _page_images(page, text, seen_xrefs):
            digest = hashlib.md5(data).digest()
            if digest in seen_md5:
                continue
            seen_md5.add(digest)
            caption = next(captions, None)
            size_kb = len(data) // 1024
            figures.append(
                {
                    "page_number": page_idx,
                    "figure_order": len(figures) + 1,
                    "figure_type": _infer_figure_type(width, height, size_kb),
                    "caption": caption[:256] if caption else None,
                    "image_size_kb": size_kb,
                    "bytes": data,
                    "width": width,
                    "height": height,
                }
            )
            if len(figures) >= FIGURE_MAX_PER_REPORT:
                return figures
    return figures


@dataclass
class ParseResult:
    title: str
    page_count: int
    full_text: str
    display_text: str
    file_hash: str
    file_size_kb: int
    institution: Optional[str] = None
    analyst: Optional[list[str]] = field(default_factory=list)
    publish_date: Optional[date] = None
    industry: Optional[list[str]] = field(default_factory=list)
    symbols: Optional[list[str]] = field(default_factory=list)
    figures: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        """将正文、展示文本、文件摘要和提取的研报元数据整理为持久化字段。"""
        return {
            "title": self.title,
            "page_count": self.page_count,
            "full_text": self.full_text,
            "display_text": self.display_text,
            "file_hash": self.file_hash,
            "file_size_kb": self.file_size_kb,
            "institution": self.institution,
            "analyst": self.analyst,
            "publish_date": self.publish_date,
            "industry": self.industry,
            "symbols": self.symbols,
            "figures": self.figures,
        }


def parse_pdf(pdf_path: Path) -> ParseResult:
    """读取研报并合并标题与正文中的元数据，机构和日期优先取自标题。"""
    with pymupdf.open(pdf_path) as doc:
        raw_title = (doc.metadata.get("title") or "").strip()
        if not raw_title or raw_title == "Untitled":
            raw_title = pdf_path.stem
        title = _extract_title(raw_title, pdf_path.name)

        # 保留空白页的下标，保证图注、图片和原始页码对齐。
        page_texts = [page.get_text() for page in doc]
        figures = _extract_images(doc, page_texts)

    full_text = normalize_text("\n".join(text for text in page_texts if text.strip()))
    text_title = _extract_title_from_text(full_text)
    if text_title and (
        _RE_HASH.match(title) or _RE_TRUNCATED.search(title) or len(text_title) > len(title) + 5
    ):
        title = text_title

    title_meta = _parse_metadata_from_title(title)
    text_meta = _extract_meta_from_text(full_text)
    industries = list(dict.fromkeys(title_meta["industry"] + text_meta["industry"]))
    return ParseResult(
        title=title,
        page_count=len(page_texts),
        full_text=full_text,
        display_text=clean_display_text(full_text),
        file_hash=compute_file_hash(pdf_path),
        file_size_kb=pdf_path.stat().st_size // 1024,
        institution=title_meta["institution"] or text_meta["institution"],
        analyst=text_meta["analyst"][:5],
        publish_date=title_meta["publish_date"] or text_meta["publish_date"],
        industry=industries or _extract_industries(full_text, 5000),
        symbols=_extract_symbols(full_text),
        figures=figures,
    )
