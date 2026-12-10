"""Starter data: categories, tools with source links, one student, sample news."""

import json
from datetime import datetime

from sqlalchemy.orm import Session

from .config import DATA_DIR
from .ingest import ingest_items, slugify
from .models import Category, Tool, ToolSource, User, UserInterest
from .auth import hash_password

# The demo account that seed makes. Change it on a real deployment.
DEMO_EMAIL = "maya@example.edu"
DEMO_PASSWORD = "cogni1234"

CATEGORIES = [
    ("General Assistant", "Chat assistants that answer questions and explain topics.",
     ["chat", "assistant", "chatbot", "gemini", "chatgpt", "copilot"]),
    ("Coding", "Code editors, autocomplete, and programming agents.",
     ["code", "coding", "developer", "programming", "ide", "repository", "python"]),
    ("Research", "Search, papers, citations, and literature review.",
     ["research", "papers", "citations", "sources", "search", "literature", "review"]),
    ("Notes & Study", "Lecture notes, flashcards, and revision.",
     ["notes", "flashcards", "study", "lecture", "revision", "notebook", "pdf"]),
    ("Writing", "Essays, grammar, paraphrasing, and long documents.",
     ["writing", "essay", "grammar", "paraphrase", "editing", "document", "report"]),
    ("Math", "Equation solvers and step-by-step math help.",
     ["math", "calculus", "algebra", "equation", "solver", "integral", "statistics"]),
    ("Presentations & Design", "Slides, posters, and visual design.",
     ["slides", "presentation", "design", "poster", "deck", "canva"]),
    ("Language", "Speaking, listening, translation, and vocabulary.",
     ["language", "translation", "pronunciation", "speaking", "vocabulary", "learner"]),
    ("Media", "Images, audio, music, and video generation.",
     ["image", "video", "music", "audio", "voice", "art", "track"]),
    ("Data & Analysis", "Spreadsheets, charts, statistics, and data reports.",
     ["data", "spreadsheet", "chart", "analytics", "csv", "statistics", "report"]),
]

TOOLS = [
    ("ChatGPT", "General Assistant", "OpenAI", "https://chat.openai.com",
     "General chat assistant for explanations, summaries, and practice questions.",
     "explaining hard topics and making practice questions", True, 20.0),
    ("Gemini", "General Assistant", "Google", "https://gemini.google.com",
     "Google chat assistant with search and workspace apps.",
     "finding and summarising information fast", True, 20.0),
    ("Claude", "Writing", "Anthropic", "https://claude.ai",
     "Writing assistant that reads long PDFs and gives careful feedback.",
     "essays, reports, and long readings", True, 20.0),
    ("GitHub Copilot", "Coding", "GitHub", "https://github.com/features/copilot",
     "Code assistant inside the editor that writes and explains code.",
     "writing code for coursework and small projects", True, 10.0),
    ("Cursor", "Coding", "Anysphere", "https://cursor.com",
     "Code editor with an agent that plans and edits many files.",
     "building and changing small projects", True, 20.0),
    ("Perplexity", "Research", "Perplexity AI", "https://www.perplexity.ai",
     "Search assistant that answers with links to real sources.",
     "finding sources you can cite", True, 20.0),
    ("Elicit", "Research", "Ought", "https://elicit.com",
     "Research assistant that finds papers and extracts their results.",
     "literature reviews and paper tables", True, 12.0),
    ("NotebookLM", "Notes & Study", "Google", "https://notebooklm.google.com",
     "Study notebook that answers only from your own documents.",
     "revision from lecture slides and papers", True, 20.0),
    ("Otter.ai", "Notes & Study", "Otter", "https://otter.ai",
     "Records lectures, writes a transcript, and makes a summary.",
     "long lectures and recorded classes", True, 16.99),
    ("Quizlet", "Notes & Study", "Quizlet", "https://quizlet.com",
     "Flashcards and practice tests from your own study sets.",
     "quick revision before a test", True, 7.99),
    ("Wolfram Alpha", "Math", "Wolfram Research", "https://www.wolframalpha.com",
     "Math and science engine that shows each step of a solution.",
     "checking math and seeing worked steps", True, 5.5),
    ("Canva Magic Studio", "Presentations & Design", "Canva", "https://www.canva.com",
     "Design tool with AI text, image, and layout tools.",
     "posters, infographics, and class slides", True, 15.0),
    ("Duolingo", "Language", "Duolingo", "https://www.duolingo.com",
     "Language lessons with short daily exercises.",
     "daily vocabulary and grammar practice", True, 12.99),
    ("Suno", "Media", "Suno", "https://suno.com",
     "Makes short songs and background music from a text prompt.",
     "music for student videos and projects", True, 10.0),
]


def _interest_weight(index: int) -> float:
    return float(max(1, 4 - index))


def seed_all(session: Session) -> None:
    """Create the baseline rows and ingest the sample news."""
    by_slug: dict[str, Category] = {}
    for name, description, keywords in CATEGORIES:
        category = Category(
            name=name,
            slug=slugify(name),
            description=description,
            keywords=keywords,
        )
        session.add(category)
        by_slug[slugify(name)] = category
    session.flush()

    tools = {}
    for name, category_name, vendor, url, description, use_case, free, price in TOOLS:
        category = by_slug[slugify(category_name)]
        tool = Tool(
            name=name,
            slug=slugify(name),
            category_id=category.id,
            vendor=vendor,
            website_url=url,
            description=description,
            use_case=use_case,
            free_tier=free,
            price_usd_month=price,
            first_seen_at=datetime.utcnow(),
        )
        session.add(tool)
        session.flush()
        session.add(ToolSource(tool_id=tool.id, url=url, source_type="website",
                               title=f"{name} website"))
        tools[name] = tool

    student = User(name="Maya Chen", email=DEMO_EMAIL,
                   password_hash=hash_password(DEMO_PASSWORD))
    session.add(student)
    session.flush()
    for index, slug in enumerate(["notes-study", "research", "writing", "coding"]):
        category = by_slug.get(slug)
        if category is not None:
            session.add(UserInterest(user_id=student.id, category_id=category.id,
                                     weight=_interest_weight(index)))
    session.flush()

    news_path = DATA_DIR / "news.json"
    if news_path.exists():
        items = json.loads(news_path.read_text(encoding="utf-8"))
        ingest_items(session, items)

    session.flush()
