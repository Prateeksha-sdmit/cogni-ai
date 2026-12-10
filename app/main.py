"""Cogni AI: FastAPI app with the page, the login, and the JSON API."""

from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import auth, config, db, llm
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


app = FastAPI(title="Cogni AI", version="2.1", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=config.STATIC_DIR), name="static")


class NewsIn(BaseModel):
    headline: str
    url: str
    source: str = "manual"
    raw_summary: str = ""


class ClassifyIn(BaseModel):
    headline: str


class SignupIn(BaseModel):
    name: str
    email: str
    password: str
    interests: list[str] = Field(default_factory=list)  # category slugs or names


class LoginIn(BaseModel):
    email: str
    password: str


# ---------- login helpers ----------

def _user_dict(session, user: User) -> dict:
    """Plain dict for the browser, so no database session is needed later."""
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "interests": [
            {"category": item.category.name, "slug": item.category.slug, "weight": item.weight}
            for item in user.interests
            if item.category is not None
        ],
    }


def _save_interests(session, user: User, keys: list[str]) -> None:
    """Turn category slugs or names into weighted user interests."""
    categories = session.scalars(select(Category)).all()
    by_key = {c.slug: c for c in categories} | {c.name.lower(): c for c in categories}
    for index, key in enumerate(keys[:8]):
        category = by_key.get(key) or by_key.get(key.lower())
        if category is None:
            continue
        exists = session.scalar(
            select(UserInterest.id).where(
                UserInterest.user_id == user.id,
                UserInterest.category_id == category.id,
            )
        )
        if exists is None:
            session.add(UserInterest(user_id=user.id, category_id=category.id,
                                     weight=float(max(1, 4 - index))))


def _set_cookie(response: Response, user_id: int) -> None:
    response.set_cookie(
        config.SESSION_COOKIE,
        auth.create_token(user_id),
        max_age=config.SESSION_DAYS * 86400,
        httponly=True,
        samesite="lax",
        secure=config.SESSION_SECURE,
        path="/",
    )


def require_user(request: Request) -> dict:
    """Return the signed-in account, or stop with 401."""
    user_id = auth.read_token(request.cookies.get(config.SESSION_COOKIE))
    if user_id is None:
        raise HTTPException(status_code=401, detail="Please sign in.")
    with db.session_scope() as session:
        user = session.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=401, detail="Please sign in.")
        return _user_dict(session, user)


# ---------- pages ----------

@app.get("/")
def index(request: Request):
    if auth.read_token(request.cookies.get(config.SESSION_COOKIE)) is None:
        return RedirectResponse("/login", status_code=303)
    return FileResponse(config.STATIC_DIR / "index.html")


@app.get("/login")
def login_page(request: Request):
    if auth.read_token(request.cookies.get(config.SESSION_COOKIE)) is not None:
        return RedirectResponse("/", status_code=303)
    return FileResponse(config.STATIC_DIR / "login.html")


# ---------- auth API ----------

@app.post("/api/auth/signup")
def signup(body: SignupIn, response: Response) -> dict:
    name = body.name.strip()
    email = body.email.strip().lower()
    if not name or "@" not in email:
        raise HTTPException(status_code=400, detail="Add your name and a valid email.")
    if len(body.password) < 6:
        raise HTTPException(status_code=400, detail="The password needs 6 characters or more.")
    with db.session_scope() as session:
        exists = session.scalar(select(User.id).where(func.lower(User.email) == email))
        if exists is not None:
            raise HTTPException(status_code=409, detail="This email already has an account.")
        user = User(name=name, email=email, password_hash=auth.hash_password(body.password))
        session.add(user)
        session.flush()
        _save_interests(session, user, body.interests)
        session.flush()
        session.refresh(user)
        payload = _user_dict(session, user)
    _set_cookie(response, payload["id"])
    return payload


@app.post("/api/auth/login")
def login(body: LoginIn, response: Response) -> dict:
    email = body.email.strip().lower()
    with db.session_scope() as session:
        user = session.scalar(select(User).where(func.lower(User.email) == email))
        if user is None or not auth.verify_password(body.password, user.password_hash):
            raise HTTPException(status_code=401, detail="Wrong email or password.")
        payload = _user_dict(session, user)
    _set_cookie(response, payload["id"])
    return payload


@app.post("/api/auth/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(config.SESSION_COOKIE, path="/")
    return {"status": "signed out"}


@app.get("/api/auth/me")
def me(user: dict = Depends(require_user)) -> dict:
    return user


# ---------- data API (all of it needs a sign-in) ----------

@app.get("/api/meta")
def meta() -> dict:
    with db.session_scope() as session:
        categories = session.scalars(select(Category).order_by(Category.name)).all()
        return {
            "backend": config.database_backend(),
            "llm": {"enabled": llm.enabled(), "model": llm.model_name()},
            "categories": [{"name": c.name, "slug": c.slug} for c in categories],
            "counts": {
                "tools": session.scalar(select(func.count(Tool.id))) or 0,
                "updates": session.scalar(select(func.count(ToolUpdate.id))) or 0,
                "news": session.scalar(select(func.count(NewsItem.id))) or 0,
            },
        }


@app.get("/api/tools")
def list_tools(user: dict = Depends(require_user)) -> list[dict]:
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
def list_news(limit: int = 20, user: dict = Depends(require_user)) -> list[dict]:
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
def classify_preview(body: ClassifyIn, user: dict = Depends(require_user)) -> dict:
    with db.session_scope() as session:
        categories = session.scalars(select(Category)).all()
        tools = session.scalars(select(Tool)).all()
        result = classify(body.headline, categories, tools)
        return result.as_dict()


@app.post("/api/news")
def add_news(body: NewsIn, user: dict = Depends(require_user)) -> dict:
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
def add_news_bulk(items: list[dict], user: dict = Depends(require_user)) -> list[dict]:
    with db.session_scope() as session:
        return ingest_items(session, items)


@app.post("/api/briefings")
def create_briefing(user: dict = Depends(require_user)) -> dict:
    """Rank the news for the signed-in account, then save the briefing."""
    with db.session_scope() as session:
        row = session.get(User, user["id"])
        if row is None:
            raise HTTPException(status_code=401, detail="Please sign in.")
        return build_briefing(session, row)


@app.get("/api/stats")
def stats(user: dict = Depends(require_user)) -> dict:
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
