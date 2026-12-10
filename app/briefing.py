"""Objective 4: two-sentence summaries and the personal briefing."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import llm
from .models import Briefing, BriefingItem, Classification, Tool, ToolUpdate, User
from .rank import rank_updates

SUMMARY_SYSTEM = (
    "You write tool-update notes for students. "
    "Use exactly two sentences. Sentence one: what changed. "
    "Sentence two: why a student should care. "
    "No greeting, no list, no extra words."
)


def fallback_summary(tool: Tool, update: ToolUpdate, headline: str) -> str:
    """Two clear sentences without a language model."""
    first = headline.strip()
    first = first.split(". ")[0].rstrip(".")
    if not first:
        first = f"{tool.name} has a new update"
    kind_word = "new tool" if update.kind == "new_tool" else "update"
    second = (
        f"{tool.name} is a {tool.category.name.lower()} tool for {tool.use_case}, "
        f"so this {kind_word} is worth a quick test."
    )
    return f"{first}. {second}"


def summarize_update(tool: Tool, update: ToolUpdate, headline: str, raw: str = "") -> tuple[str, str]:
    """Return (two-sentence summary, model name)."""
    text = llm.chat_text(
        SUMMARY_SYSTEM,
        (
            f"Tool: {tool.name}\n"
            f"Category: {tool.category.name}\n"
            f"Change type: {update.kind}\n"
            f"Headline: {headline}\n"
            f"Details: {raw or 'none'}"
        ),
    )
    if text:
        summary = llm.two_sentences(text)
        if summary:
            return summary, llm.model_name()
    return fallback_summary(tool, update, headline), "rules"


def collect_candidates(session: Session, limit: int = 40) -> list[dict]:
    """Load recent tool updates with the counts that ranking needs."""
    update_counts = dict(
        session.execute(
            select(ToolUpdate.tool_id, func.count(ToolUpdate.id)).group_by(ToolUpdate.tool_id)
        ).all()
    )
    updates = session.scalars(
        select(ToolUpdate).order_by(ToolUpdate.published_at.desc()).limit(limit)
    ).all()
    return [
        {
            "tool": update.tool,
            "update": update,
            "update_count": int(update_counts.get(update.tool_id, 0)),
            "news": update.news_item,
        }
        for update in updates
    ]


def build_briefing(session: Session, user: User, top_n: int = 8) -> dict:
    """Rank the updates, summarize the winners, save the briefing."""
    now = datetime.utcnow()
    interests = {item.category_id: item.weight for item in user.interests}
    interest_names = {item.category.name for item in user.interests} or {"none yet"}

    ranked = rank_updates(collect_candidates(session), interests, now)[:top_n]

    briefing = Briefing(
        user_id=user.id,
        created_at=now,
        model=llm.model_name(),
        markdown="",
    )
    session.add(briefing)
    session.flush()

    lines = [
        f"# Cogni AI briefing for {user.name}",
        "",
        f"Date: {now:%d %B %Y}. Model: {llm.model_name()}.",
        "",
        "## Your interests",
        "",
        "- " + ", ".join(sorted(interest_names)),
        "",
        "## Top updates",
        "",
    ]

    for position, row in enumerate(ranked, start=1):
        tool, update, news = row["tool"], row["update"], row["news"]
        summary = update.summary
        if not summary:
            summary, summary_model = summarize_update(tool, update, news.headline, news.raw_summary)
            update.summary = summary
            update.summary_model = summary_model
        kind_label = "New tool" if update.kind == "new_tool" else "Update"
        lines += [
            f"### {position}. {tool.name} — {kind_label}",
            "",
            summary,
            "",
            f"- Score: {round(row['score'] * 100)}/100 "
            f"(interest {round(row['interest_score'] * 100)}, "
            f"recency {round(row['recency_score'] * 100)}, "
            f"novelty {round(row['novelty_score'] * 100)})",
            f"- Category: {tool.category.name}",
            f"- Source: {news.source or 'unknown'} — {news.url}",
            "",
        ]
        session.add(
            BriefingItem(
                briefing_id=briefing.id,
                tool_id=tool.id,
                update_id=update.id,
                position=position,
                score=row["score"],
                interest_score=row["interest_score"],
                recency_score=row["recency_score"],
                novelty_score=row["novelty_score"],
                summary=summary,
            )
        )

    if not ranked:
        lines += ["No updates yet. Add news with the API or the CLI first.", ""]

    lines += [
        "## How to read this",
        "",
        "- Interest: how well the tool's category matches your listed interests.",
        "- Recency: newer news scores higher. The score halves every 10 days.",
        "- Novelty: a brand-new tool beats a small update.",
        "",
        "Score = 0.45 x interest + 0.30 x recency + 0.25 x novelty.",
        "",
    ]

    briefing.markdown = "\n".join(lines)
    session.flush()

    return {
        "briefing_id": briefing.id,
        "markdown": briefing.markdown,
        "model": briefing.model,
        "items": [
            {
                "tool": row["tool"].name,
                "category": row["tool"].category.name,
                "kind": row["update"].kind,
                "summary": item.summary,
                "score": row["score"],
                "interest": row["interest_score"],
                "recency": row["recency_score"],
                "novelty": row["novelty_score"],
                "source": row["news"].url,
                "published_at": row["update"].published_at.isoformat(timespec="seconds"),
            }
            for row, item in zip(ranked, session.scalars(
                select(BriefingItem).where(BriefingItem.briefing_id == briefing.id)
                .order_by(BriefingItem.position)
            ).all())
        ],
    }
