"""Cogni AI: FastAPI app with the page and the JSON API."""

from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import config, db, llm
from .briefing import build_briefing
from .classify import classify
from .ingest import ingest_item, ingest_items
from .models import (
    Briefing,
    BriefingItem,
    Category,
    Classification,
    NewsItem,
    Tool,
    ToolSource,
    ToolUpdate,
    User,
    UserInterest,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db(seed=True)
    yield


app = FastAPI(title="Cogni AI", version="2.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


class NewsIn(BaseModel):
    headline: str
    url: str
    source: str = "manual"
    raw_summary: str = ""


class UserIn(BaseModel):
    name: str
    email: str
    interests: list[str] = Field(default_factory=list)  # category slugs or names


class ClassifyIn(BaseModel):
    headline: str


@app.get("/")
def index() -> FileResponse:
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/api/meta")
def meta() -> dict:
    with db.session_scope() as session:
        categories = session.scalars(select(Category).order_by(Category.name)).all()
        users = session.scalars(select(User).order_by(User.name)).all()
        return {
            "backend": config.database_backend(),
            "llm": {"enabled": llm.enabled(), "model": llm.model_name()},
            "categories": [{"name": c.name, "slug": c.slug} for c in categories],
            "users": [{"id": u.id, "name": u.name, "email": u.email} for u in users],
            "counts": {
                "tools": session.scalar(select(func.count(Tool.id))) or 0,
                "updates": session.scalar(select(func.count(ToolUpdate.id))) or 0,
                "news": session.scalar(select(func.count(NewsItem.id))) or 0,
            },
        }


@app.get("/api/tools")
def list_tools() -> list[dict]:
    with db.session_scope() as session:
        tools = session.scalars(select(Tool).order_by(Tool.name)).all()
        result = []
        for tool in tools:
            updates = session.scalars(
                select(ToolUpdate).where(ToolUpdate.tool_id == tool.id)
                .order_by(ToolUpdate.published_at.desc()).limit(5)
            ).all()
            sources = session.scalars(
                select(ToolSource).where(ToolSource.tool_id == tool.id)
            ).all()
            result.append({
                "id": tool.id,
                "name": tool.name,
                "category": tool.category.name,
                "vendor": tool.vendor,
                "website_url": tool.website_url,
                "description": tool.description,
                "free_tier": tool.free_tier,
                "price_usd_month": tool.price_usd_month,
                "first_seen_at": tool.first_seen_at.isoformat(timespec="seconds"),
                "sources": [{"url": s.url, "type": s.source_type} for s in sources],
                "updates": [
                    {
                        "id": u.id,
                        "kind": u.kind,
                        "summary": u.summary,
                        "published_at": u.published_at.isoformat(timespec="seconds"),
                    }
                    for u in updates
                ],
            })
        return result


@app.get("/api/news")
def list_news(limit: int = 20) -> list[dict]:
    with db.session_scope() as session:
        items = session.scalars(
            select(NewsItem).order_by(NewsItem.published_at.desc()).limit(limit)
        ).all()
        return [
            {
                "id": item.id,
                "headline": item.headline,
                "url": item.url,
                "source": item.source,
                "published_at": item.published_at.isoformat(timespec="seconds"),
                "classification": None if item.classification is None else {
                    "kind": item.classification.kind,
                    "category": item.classification.category.name if item.classification.category else None,
                    "tool": item.classification.tool.name if item.classification.tool else None,
                    "confidence": item.classification.confidence,
                    "rationale": item.classification.rationale,
                    "model": item.classification.model,
                },
            }
            for item in items
        ]


@app.post("/api/classify")
def classify_preview(body: ClassifyIn) -> dict:
    with db.session_scope() as session:
        categories = session.scalars(select(Category)).all()
        tools = session.scalars(select(Tool)).all()
        result = classify(body.headline, categories, tools)
        return result.as_dict()


@app.post("/api/news")
def add_news(body: NewsIn) -> dict:
    with db.session_scope() as session:
        report = ingest_item(
            session,
            headline=body.headline,
            url=body.url,
            source=body.source,
            published_at=datetime.utcnow(),
            raw_summary=body.raw_summary,
        )
        if report["status"] == "duplicate":
            raise HTTPException(status_code=409, detail="This URL is already in the database.")
        return report


@app.post("/api/news/bulk")
def add_news_bulk(items: list[dict]) -> list[dict]:
    with db.session_scope() as session:
        return ingest_items(session, items)


@app.get("/api/users")
def list_users() -> list[dict]:
    with db.session_scope() as session:
        users = session.scalars(select(User).order_by(User.name)).all()
        return [
            {
                "id": user.id,
                "name": user.name,
                "email": user.email,
                "interests": [
                    {"category": item.category.name, "weight": item.weight}
                    for item in user.interests
                ],
            }
            for user in users
        ]


@app.post("/api/users")
def create_user(body: UserIn) -> dict:
    with db.session_scope() as session:
        categories = session.scalars(select(Category)).all()
        by_key = {c.slug: c for c in categories} | {c.name.lower(): c for c in categories}
        user = User(name=body.name, email=body.email)
        session.add(user)
        session.flush()
        for index, key in enumerate(body.interests):
            category = by_key.get(key) or by_key.get(key.lower())
            if category is not None:
                session.add(UserInterest(user_id=user.id, category_id=category.id,
                                         weight=float(max(1, 4 - index))))
        session.flush()
        return {"id": user.id, "name": user.name, "email": user.email}


@app.post("/api/briefings")
def create_briefing(user_id: int) -> dict:
    with db.session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="user not found")
        return build_briefing(session, user)


@app.get("/api/stats")
def stats() -> dict:
    with db.session_scope() as session:
        by_kind = dict(
            session.execute(
                select(Classification.kind, func.count(Classification.id))
                .group_by(Classification.kind)
            ).all()
        )
        return {
            "backend": config.database_backend(),
            "llm": config.llm_name(),
            "categories": session.scalar(select(func.count(Category.id))) or 0,
            "tools": session.scalar(select(func.count(Tool.id))) or 0,
            "sources": session.scalar(select(func.count(ToolSource.id))) or 0,
            "news": session.scalar(select(func.count(NewsItem.id))) or 0,
            "updates": session.scalar(select(func.count(ToolUpdate.id))) or 0,
            "classifications": by_kind,
            "users": session.scalar(select(func.count(User.id))) or 0,
            "briefings": session.scalar(select(func.count(Briefing.id))) or 0,
            "briefing_items": session.scalar(select(func.count(BriefingItem.id))) or 0,
            "classified_by": dict(
                session.execute(
                    select(Classification.model, func.count(Classification.id))
                    .group_by(Classification.model)
                ).all()
            ),
        }
