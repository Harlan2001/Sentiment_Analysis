"""Deterministic four-asset entity recognition for Agent chat answers.

Only recognizes explicitly supported fixed-income asset/indicator targets
(CN Gov Bond, Credit Bond overall spread, Treasury Futures positions, US Treasury)
so the frontend never guesses or fabricates clickable links for unsupported entities.
"""

from __future__ import annotations

import re
from typing import Any

_ENTITY_SPECS: list[tuple[re.Pattern[str], str, str, str | None, str | None]] = [
    # (pattern, asset, label_template, term, variety)
    # 1. 美债 & 中美利差（优先于“国债”避免“美国国债”误匹配中国国债）
    (re.compile(r"30\s*(?:年期?|Y)美债"), "us_treasury", "30Y 美债", "30Y", None),
    (re.compile(r"10\s*(?:年期?|Y)美债"), "us_treasury", "10Y 美债", "10Y", None),
    (re.compile(r"2\s*(?:年期?|Y)美债"), "us_treasury", "2Y 美债", "2Y", None),
    (re.compile(r"中美利差"), "us_treasury", "中美利差 (10Y)", "10Y", None),
    (re.compile(r"美国国债|美债收益率|美债"), "us_treasury", "美债 (10Y)", "10Y", None),
    # 2. 国债期货（优先于“国债”避免“国债期货”误匹配中国国债）
    (re.compile(r"30\s*年期?国债期货|(?<![A-Za-z])TL\s*(?:合约|主力|期货)"), "treasury_futures", "国债期货 TL (30Y)", None, "TL"),
    (re.compile(r"10\s*年期?国债期货|(?<![A-Za-z])T\s*(?:合约|主力)(?!F|S|L)"), "treasury_futures", "国债期货 T (10Y)", None, "T"),
    (re.compile(r"5\s*年期?国债期货|(?<![A-Za-z])TF\s*(?:合约|主力|期货)"), "treasury_futures", "国债期货 TF (5Y)", None, "TF"),
    (re.compile(r"2\s*年期?国债期货|(?<![A-Za-z])TS\s*(?:合约|主力|期货)"), "treasury_futures", "国债期货 TS (2Y)", None, "TS"),
    (re.compile(r"国债期货"), "treasury_futures", "国债期货 T (10Y)", None, "T"),
    # 3. 信用债整体利差（仅整体曲线，不匹配单券/主体）
    (re.compile(r"10\s*(?:年期?|Y)信用利差"), "credit_bond", "信用利差 (10Y)", "10Y", None),
    (re.compile(r"5\s*(?:年期?|Y)信用利差"), "credit_bond", "信用利差 (5Y)", "5Y", None),
    (re.compile(r"3\s*(?:年期?|Y)信用利差"), "credit_bond", "信用利差 (3Y)", "3Y", None),
    (re.compile(r"1\s*(?:年期?|Y)信用利差"), "credit_bond", "信用利差 (1Y)", "1Y", None),
    (re.compile(r"信用利差|信用债|中短期票据"), "credit_bond", "信用债整体利差 (10Y)", "10Y", None),
    # 4. 中国国债
    (re.compile(r"30\s*(?:年期?|Y)(?:中国)?国债"), "cn_gov_bond", "中国国债 30Y", "30Y", None),
    (re.compile(r"10\s*(?:年期?|Y)(?:中国)?国债"), "cn_gov_bond", "中国国债 10Y", "10Y", None),
    (re.compile(r"7\s*(?:年期?|Y)(?:中国)?国债"), "cn_gov_bond", "中国国债 7Y", "7Y", None),
    (re.compile(r"5\s*(?:年期?|Y)(?:中国)?国债"), "cn_gov_bond", "中国国债 5Y", "5Y", None),
    (re.compile(r"3\s*(?:年期?|Y)(?:中国)?国债"), "cn_gov_bond", "中国国债 3Y", "3Y", None),
    (re.compile(r"2\s*(?:年期?|Y)(?:中国)?国债"), "cn_gov_bond", "中国国债 2Y", "2Y", None),
    (re.compile(r"1\s*(?:年期?|Y)(?:中国)?国债"), "cn_gov_bond", "中国国债 1Y", "1Y", None),
    (re.compile(r"中国国债|(?<!美国)国债收益率|国债期限曲线"), "cn_gov_bond", "中国国债 10Y", "10Y", None),
]


def extract_chat_entities(markdown: str) -> list[dict[str, Any]]:
    """Return deduplicated, server-validated four-asset entities mentioned in text."""
    if not isinstance(markdown, str) or not markdown.strip():
        return []

    found: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    occupied_spans: list[tuple[int, int]] = []

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in occupied_spans)

    for pattern, asset, label, term, variety in _ENTITY_SPECS:
        for match in pattern.finditer(markdown):
            start, end = match.span()
            if _overlaps(start, end):
                continue
            occupied_spans.append((start, end))
            suffix = variety or term or "default"
            entity_id = f"{asset}:{suffix}"
            if entity_id in seen_ids:
                continue
            seen_ids.add(entity_id)
            found.append({
                "id": entity_id,
                "asset": asset,
                "label": label,
                "match_text": match.group(0),
                "term": term,
                "variety": variety,
            })
            break
    return found
