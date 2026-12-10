"""News ingestion: classify, resolve the tool, store the update history."""

import re
import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .briefing import summarize_update
from .classify import classify
from .models import Category, Classification, NewsItem, Tool, ToolSource, ToolUpdate, utcnow


def slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:110] or "item"


def resolve_tool(session: Session, result, categories: list) -> Tool | None:
    """Find the tool by name, or create it for a new-tool story."""
    name = (result.tool_name or "").strip()
    if name:
        found = session.scalar(select(Tool).where(Tool.name.ilike(name)))
        if found:
            return found

    if result.kind != "new_tool" or not name:
        return None

    category = next((item for item in categories if item.name == result.category), None)
    if category is None:
        return None

    existing_slug = session.scalar(select(Tool).where(Tool.slug == slugify(name)))
    if existing_slug:
        return existing_slug

    tool = Tool(
        name=name,
        slug=slugify(name),
        category_id=category.id,
        description=f"Discovered by the Cogni AI news agent.",
        use_case=f"{category.name.lower()} work",
        free_tier=True,
    )
    session.add(tool)
    session.flush()
    return tool


def ingest_item(
    session: Session,
    headline: str,
    url: str,
    source: str = "",
    published_at: datetime | None = None,
    raw_summary: str = "",
) -> dict:
    """Run the full pipeline for one news item and return a report."""
    existing = session.scalar(select(NewsItem).where(NewsItem.url == url))
    if existing:
        return {"status": "duplicate", "url": url, "news_item_id": existing.id}

    categories = session.scalars(select(Category)).all()
    tools = session.scalars(select(Tool)).all()
    result = classify(headline, categories, tools)

    news = NewsItem(
        headline=headline[:500],
        url=url[:500],
        source=(source or "manual")[:120],
        raw_summary=raw_summary,
        published_at=published_at or utcnow(),
    )
    session.add(news)
    session.flush()

    category = next((item for item in categories if item.name == result.category), categories[0])
    tool = resolve_tool(session, result, categories)

    if tool is not None and tool.category_id is None:
        tool.category_id = category.id
    if result.kind == "new_tool" and tool is not None:
        # Keep the first source link of a discovered tool (objective 1).
        if not session.scalar(select(ToolSource).where(ToolSource.tool_id == tool.id)):
            session.add(ToolSource(tool_id=tool.id, url=url[:500], source_type="announcement",
                                   title=headline[:255]))
        if tool.website_url == "":
            tool.website_url = url[:500]

    classification = Classification(
        news_item_id=news.id,
        category_id=(tool.category_id if tool else category.id),
        tool_id=tool.id if tool else None,
        tool_name_raw=result.tool_name[:120],
        kind=result.kind,
        confidence=result.confidence,
        rationale=result.rationale,
        model=result.model,
    )
    session.add(classification)

    update = None
    summary = ""
    summary_model = ""
    if tool is not None and result.kind in {"new_tool", "update"}:
        update = ToolUpdate(
            tool_id=tool.id,
            news_item_id=news.id,
            kind=result.kind,
            changes={
                "headline": headline,
                "confidence": result.confidence,
                "rationale": result.rationale,
            },
            published_at=news.published_at,
        )
        session.add(update)
        session.flush()
        summary, summary_model = summarize_update(tool, update, headline, raw_summary)
        update.summary = summary
        update.summary_model = summary_model

    return {
        "status": "stored",
        "news_item_id": news.id,
        "headline": headline,
        "kind": result.kind,
        "confidence": result.confidence,
        "category": category.name,
        "tool": tool.name if tool else None,
        "tool_created": bool(tool and result.kind == "new_tool"),
        "rationale": result.rationale,
        "classifier": result.model,
        "summary": summary,
        "summary_model": summary_model,
        "source": url,
    }


def ingest_items(session: Session, items: list[dict]) -> list[dict]:
    """Ingest a list of dicts with headline, url, source, days_ago, raw_summary."""
    reports = []
    now = utcnow()
    for item in items:
        days = item.get("days_ago")
        published = item.get("published_at")
        if published is None:
            offset = float(days) if days is not None else 0.0
            published = datetime.fromtimestamp(now.timestamp() - offset * 86400)
        reports.append(
            ingest_item(
                session,
                headline=item["headline"],
                url=item["url"],
                source=item.get("source", ""),
                published_at=published,
                raw_summary=item.get("raw_summary", ""),
            )
        )
    return reports


def fetch_rss(url: str, limit: int = 20) -> list[dict]:
    """Read a public RSS or Atom feed into news dicts. Needs internet."""
    response = httpx.get(url, timeout=20, follow_redirects=True,
                         headers={"User-Agent": "CogniAI/1.0"})
    response.raise_for_status()
    root = ET.fromstring(response.content)
    items = []
    for node in root.iter():
        if node.tag.split("}")[-1] not in {"item", "entry"}:
            continue
        fields = {child.tag.split("}")[-1]: (child.text or "").strip() for child in node}
        title = fields.get("title", "")
        link = fields.get("link", "")
        if not title or not link:
            continue
        published = utcnow()
        raw_date = fields.get("pubDate") or fields.get("published") or fields.get("updated")
        if raw_date:
            try:
                published = parsedate_to_datetime(raw_date).replace(tzinfo=None)
            except (TypeError, ValueError):
                try:
                    published = datetime.fromisoformat(raw_date.replace("Z", "+00:00")).replace(tzinfo=None)
                except ValueError:
                    pass
        items.append({
            "headline": title,
            "url": link,
            "source": url,
            "published_at": published,
            "raw_summary": re.sub(r"<[^>]+>", "", fields.get("description", ""))[:1000],
        })
        if len(items) >= limit:
            break
    return items
