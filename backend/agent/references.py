"""Collect and validate auditable multi-source (news + web) references from Agent tool results."""

from __future__ import annotations

import hashlib
from typing import Any, Iterable
from urllib.parse import urlsplit

NewsReference = dict[str, Any]
ReferenceItem = dict[str, Any]


def _safe_source_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > 2048:
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return value


def _web_citation_id(url: str) -> str:
    return f"web:{hashlib.sha256(url.encode('utf-8')).hexdigest()[:12]}"


def _candidate(value: dict[str, Any]) -> NewsReference | None:
    title = value.get("title")
    raw_id = value.get("news_id", value.get("id"))
    if not isinstance(title, str) or not title.strip() or raw_id is None:
        return None
    try:
        news_id = int(raw_id)
    except (TypeError, ValueError):
        return None
    if news_id <= 0:
        return None
    publish_time = value.get("publish_time", value.get("pub_time"))
    source = value.get("source")
    return {
        "news_id": news_id,
        "title": title.strip()[:500],
        "publish_time": str(publish_time) if publish_time is not None else None,
        "source": str(source).strip()[:200] if source is not None else None,
        "source_url": _safe_source_url(value.get("source_url", value.get("url"))),
    }


def _enrich_news_reference(item: NewsReference) -> ReferenceItem:
    news_id = int(item["news_id"])
    return {
        **item,
        "citation_id": f"news:{news_id}",
        "source_type": "news",
        "published_at": item.get("publish_time"),
        "publisher": item.get("source"),
    }


def _web_candidate(value: dict[str, Any]) -> ReferenceItem | None:
    url = _safe_source_url(value.get("url"))
    if not url:
        return None
    title = value.get("title")
    clean_title = title.strip()[:500] if isinstance(title, str) and title.strip() else urlsplit(url).netloc
    publisher = value.get("publisher") or urlsplit(url).netloc.removeprefix("www.")
    published_at = value.get("published_at")
    fetched_at = value.get("fetched_at")
    snippet = value.get("snippet")
    return {
        "citation_id": str(value.get("citation_id") or _web_citation_id(url)),
        "source_type": "web",
        "title": clean_title,
        "publisher": str(publisher).strip()[:200],
        "url": url,
        "source_url": url,
        "published_at": str(published_at).strip()[:40] if published_at else None,
        "fetched_at": str(fetched_at).strip()[:40] if fetched_at else None,
        "snippet": str(snippet).strip()[:500] if isinstance(snippet, str) and snippet.strip() else None,
    }


def extract_news_references(tool_name: str, result: Any) -> list[NewsReference]:
    """Extract news records only from actual news-tool results."""
    if not tool_name.startswith("news_"):
        return []
    found: list[NewsReference] = []

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            item = _candidate(value)
            if item:
                found.append(item)
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(result)
    return merge_news_references([], found)


def extract_web_references(tool_name: str, result: Any) -> list[ReferenceItem]:
    """Extract server-verified web citations only from web_search / web_fetch results."""
    if tool_name not in {"web_search", "web_fetch"} or not isinstance(result, dict):
        return []
    if result.get("status") != "ok":
        return []
    found: list[ReferenceItem] = []
    if tool_name == "web_search":
        for raw in result.get("results") or []:
            if isinstance(raw, dict):
                item = _web_candidate(raw)
                if item:
                    found.append(item)
    elif tool_name == "web_fetch":
        item = _web_candidate(result)
        if item:
            found.append(item)
    return merge_references([], found)


def extract_references(tool_name: str, result: Any) -> list[ReferenceItem]:
    """Extract normalized citations from any supported Agent tool result."""
    if tool_name.startswith("news_"):
        return [_enrich_news_reference(item) for item in extract_news_references(tool_name, result)]
    if tool_name in {"web_search", "web_fetch"}:
        return extract_web_references(tool_name, result)
    return []


def _ref_key(item: ReferenceItem) -> str:
    if item.get("source_type") == "web" or item.get("citation_id", "").startswith("web:"):
        url = item.get("url") or item.get("source_url") or ""
        return str(item.get("citation_id") or _web_citation_id(str(url)))
    return f"news:{int(item['news_id'])}"


def merge_references(
    current: Iterable[ReferenceItem], incoming: Iterable[ReferenceItem]
) -> list[ReferenceItem]:
    merged: list[ReferenceItem] = []
    positions: dict[str, int] = {}
    for item in [*current, *incoming]:
        key = _ref_key(item)
        if key in positions:
            existing = merged[positions[key]]
            for field in (
                "title",
                "publish_time",
                "published_at",
                "fetched_at",
                "source",
                "publisher",
                "source_url",
                "url",
                "snippet",
            ):
                if not existing.get(field) and item.get(field):
                    existing[field] = item[field]
            continue
        positions[key] = len(merged)
        merged.append(dict(item))
    return merged


def merge_news_references(
    current: Iterable[NewsReference], incoming: Iterable[NewsReference]
) -> list[NewsReference]:
    return merge_references(current, incoming)


def cited_references(
    markdown: str, references: Iterable[ReferenceItem]
) -> list[ReferenceItem]:
    """Keep only references actually obtained via tools and referenced in the final answer.

    Model-hallucinated URLs are never trusted on their own: every returned citation
    must match a tool-collected URL, internal news ID/path, or title.
    """
    selected: list[ReferenceItem] = []
    for item in references:
        source_type = item.get("source_type") or ("web" if item.get("url") and not item.get("news_id") else "news")
        url = item.get("url") or item.get("source_url")
        title = str(item.get("title") or "")
        if source_type == "web":
            mentioned = (
                (isinstance(url, str) and url in markdown)
                or (bool(title) and title in markdown)
                or (isinstance(item.get("citation_id"), str) and item["citation_id"] in markdown)
            )
        else:
            news_id = int(item["news_id"])
            mentioned = (
                (isinstance(url, str) and url in markdown)
                or f"/news/{news_id}" in markdown
                or f"新闻ID：{news_id}" in markdown
                or f"新闻ID:{news_id}" in markdown
                or (bool(title) and title in markdown)
            )
        if mentioned:
            normalized = dict(item)
            normalized["source_type"] = source_type
            normalized["index"] = len(selected) + 1
            selected.append(normalized)
    return selected


def cited_news_references(
    markdown: str, references: Iterable[NewsReference]
) -> list[NewsReference]:
    selected: list[NewsReference] = []
    for item in references:
        if item.get("source_type") == "web" or item.get("news_id") is None:
            continue
        news_id = int(item["news_id"])
        source_url = item.get("source_url")
        mentioned = (
            (isinstance(source_url, str) and source_url in markdown)
            or f"/news/{news_id}" in markdown
            or f"新闻ID：{news_id}" in markdown
            or f"新闻ID:{news_id}" in markdown
            or str(item.get("title") or "") in markdown
        )
        if mentioned:
            selected.append({
                "index": len(selected) + 1,
                "news_id": news_id,
                "title": item.get("title"),
                "publish_time": item.get("publish_time"),
                "source": item.get("source"),
                "source_url": source_url,
            })
    return selected
