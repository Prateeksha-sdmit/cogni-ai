"""SQLAlchemy models. The same schema runs on MySQL and on SQLite."""

from datetime import datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False, unique=True)
    slug = Column(String(80), nullable=False, unique=True)
    description = Column(String(255), nullable=False, default="")
    keywords = Column(JSON, nullable=False, default=list)

    tools = relationship("Tool", back_populates="category")


class Tool(Base):
    __tablename__ = "tools"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False, unique=True)
    slug = Column(String(120), nullable=False, unique=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=False)
    vendor = Column(String(120), nullable=False, default="")
    website_url = Column(String(500), nullable=False, default="")
    description = Column(Text, nullable=False, default="")
    use_case = Column(String(255), nullable=False, default="")
    free_tier = Column(Boolean, nullable=False, default=True)
    price_usd_month = Column(Float, nullable=False, default=0.0)
    first_seen_at = Column(DateTime, nullable=False, default=utcnow)

    category = relationship("Category", back_populates="tools")
    sources = relationship("ToolSource", back_populates="tool", cascade="all, delete-orphan")
    updates = relationship("ToolUpdate", back_populates="tool", cascade="all, delete-orphan")


class ToolSource(Base):
    """A link where the tool was announced or documented (objective 1)."""

    __tablename__ = "tool_sources"
    __table_args__ = (UniqueConstraint("tool_id", "url", name="uq_source_tool_url"),)

    id = Column(Integer, primary_key=True)
    tool_id = Column(Integer, ForeignKey("tools.id"), nullable=False)
    url = Column(String(500), nullable=False)
    source_type = Column(String(40), nullable=False, default="website")
    title = Column(String(255), nullable=False, default="")
    added_at = Column(DateTime, nullable=False, default=utcnow)

    tool = relationship("Tool", back_populates="sources")


class NewsItem(Base):
    __tablename__ = "news_items"

    id = Column(Integer, primary_key=True)
    headline = Column(String(500), nullable=False)
    url = Column(String(500), nullable=False, unique=True)
    source = Column(String(120), nullable=False, default="")
    raw_summary = Column(Text, nullable=False, default="")
    published_at = Column(DateTime, nullable=False, default=utcnow)
    fetched_at = Column(DateTime, nullable=False, default=utcnow)

    classification = relationship("Classification", back_populates="news_item", uselist=False)
    updates = relationship("ToolUpdate", back_populates="news_item")


class Classification(Base):
    """LLM output for one news item (objective 2)."""

    __tablename__ = "classifications"

    id = Column(Integer, primary_key=True)
    news_item_id = Column(Integer, ForeignKey("news_items.id"), nullable=False, unique=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=True)
    tool_id = Column(Integer, ForeignKey("tools.id"), nullable=True)
    tool_name_raw = Column(String(120), nullable=False, default="")
    kind = Column(String(20), nullable=False, default="unrelated")  # new_tool | update | unrelated
    confidence = Column(Float, nullable=False, default=0.0)
    rationale = Column(Text, nullable=False, default="")
    model = Column(String(80), nullable=False, default="rules")
    created_at = Column(DateTime, nullable=False, default=utcnow)

    news_item = relationship("NewsItem", back_populates="classification")
    category = relationship("Category")
    tool = relationship("Tool")


class ToolUpdate(Base):
    """Update history for one tool (objective 1) with its two-sentence brief."""

    __tablename__ = "tool_updates"

    id = Column(Integer, primary_key=True)
    tool_id = Column(Integer, ForeignKey("tools.id"), nullable=False)
    news_item_id = Column(Integer, ForeignKey("news_items.id"), nullable=False)
    kind = Column(String(20), nullable=False, default="update")
    summary = Column(Text, nullable=False, default="")
    summary_model = Column(String(80), nullable=False, default="rules")
    changes = Column(JSON, nullable=False, default=dict)
    published_at = Column(DateTime, nullable=False, default=utcnow)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    tool = relationship("Tool", back_populates="updates")
    news_item = relationship("NewsItem", back_populates="updates")


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    name = Column(String(120), nullable=False)
    email = Column(String(200), nullable=False, unique=True)
    password_hash = Column(String(255), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)

    interests = relationship("UserInterest", back_populates="user", cascade="all, delete-orphan")
    briefings = relationship("Briefing", back_populates="user", cascade="all, delete-orphan")


class UserInterest(Base):
    __tablename__ = "user_interests"
    __table_args__ = (UniqueConstraint("user_id", "category_id", name="uq_interest_user_category"),)

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=False)
    weight = Column(Float, nullable=False, default=1.0)

    user = relationship("User", back_populates="interests")
    category = relationship("Category")


class Briefing(Base):
    __tablename__ = "briefings"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    model = Column(String(80), nullable=False, default="rules")
    markdown = Column(Text, nullable=False, default="")

    user = relationship("User", back_populates="briefings")
    items = relationship("BriefingItem", back_populates="briefing", cascade="all, delete-orphan")


class BriefingItem(Base):
    __tablename__ = "briefing_items"

    id = Column(Integer, primary_key=True)
    briefing_id = Column(Integer, ForeignKey("briefings.id"), nullable=False)
    tool_id = Column(Integer, ForeignKey("tools.id"), nullable=False)
    update_id = Column(Integer, ForeignKey("tool_updates.id"), nullable=False)
    position = Column(Integer, nullable=False, default=0)
    score = Column(Float, nullable=False, default=0.0)
    interest_score = Column(Float, nullable=False, default=0.0)
    recency_score = Column(Float, nullable=False, default=0.0)
    novelty_score = Column(Float, nullable=False, default=0.0)
    summary = Column(Text, nullable=False, default="")

    briefing = relationship("Briefing", back_populates="items")
    tool = relationship("Tool")
    update = relationship("ToolUpdate")
