"""Objective 2: classify AI news and tell a new tool from an update.

The LLM does the work when an API key is set. If the LLM is off or returns
bad JSON, a rule-based classifier runs instead. Both return the same shape,
so the rest of the app does not care which one answered.
"""

import re
from dataclasses import asdict, dataclass

from . import llm

KINDS = ("new_tool", "update", "unrelated")

NEW_WORDS = (
    "launch", "introduc", "unveil", "debut", "releas", "ships", "enters",
    "new tool", "now available", "opens to", "comes to",
)
UPDATE_WORDS = (
    "update", "adds", "added", "now support", "rolls out", "rolled out",
    "improve", "upgrade", "expand", "brings", "bring", "gets", "version",
    "redesign", "integrat", "support", "feature", "mode", "new",
)
OFF_TOPIC_WORDS = (
    "funding", "raises", "raised", "valuation", "lawsuit", "sues",
    "acquisition", "acquires", "stock", "ipo", "antitrust", "layoff",
    "regulation", "policy", "ai act", "ban", "ceo", "earnings",
)

IGNORED_NAMES = {"New", "The", "This", "A", "An", "AI", "Tool", "New Tool"}

NAME_PATTERNS = (
    re.compile(r"[Nn]ew tool ([A-Z][\w.+-]*(?:\s+[A-Z][\w.+-]*)?)"),
    re.compile(
        r"([A-Z][\w.+-]*(?:\s+(?:[A-Z][\w.+-]*|AI))*)\s+"
        r"(?:launch|introduc|unveil|releas|ship|debut|add|roll|bring|get)"
    ),
)


@dataclass
class Result:
    kind: str
    category: str
    tool_name: str
    confidence: float
    rationale: str
    model: str

    def as_dict(self) -> dict:
        return asdict(self)


def _has(text: str, words: tuple[str, ...] | list[str]) -> list[str]:
    return [word for word in words if word in text]


def extract_tool_name(headline: str) -> str:
    """Find the product name in a headline with simple patterns."""
    for pattern in NAME_PATTERNS:
        match = pattern.search(headline)
        if match:
            name = match.group(1).strip()
            if name not in IGNORED_NAMES:
                return name[:120]
    return ""


def guess_category(headline: str, categories: list) -> tuple[str, int]:
    """Return the category name with the most keyword hits."""
    text = headline.lower()
    best_name, best_hits = "", 0
    for category in categories:
        hits = sum(1 for keyword in (category.keywords or []) if keyword in text)
        if hits > best_hits:
            best_name, best_hits = category.name, hits
    return best_name, best_hits


def classify_rules(headline: str, categories: list, tools: list) -> Result:
    text = headline.lower()
    tool = next((item for item in tools if item.name.lower() in text), None)

    if tool is not None:
        category_name = tool.category.name
        tool_name = tool.name
        category_hits = 2
    else:
        category_name, category_hits = guess_category(headline, categories)
        tool_name = extract_tool_name(headline)

    off_topic = _has(text, OFF_TOPIC_WORDS)
    new_hits = _has(text, NEW_WORDS)
    update_hits = _has(text, UPDATE_WORDS)

    if off_topic and tool is None:
        kind = "unrelated"
        rationale = "Contains off-topic words: " + ", ".join(off_topic[:3]) + "."
    elif new_hits and tool is None:
        kind = "new_tool"
        rationale = "Launch words (" + ", ".join(new_hits[:2]) + ") and no known tool name."
    elif tool is not None and update_hits:
        kind = "update"
        rationale = f"Known tool {tool.name} with change words: " + ", ".join(update_hits[:3]) + "."
    elif tool is not None:
        kind = "update"
        rationale = f"Known tool {tool.name} is named in the headline."
    elif new_hits:
        kind = "new_tool"
        rationale = "Launch words (" + ", ".join(new_hits[:2]) + ") without a known tool."
    elif update_hits and category_hits:
        kind = "update"
        rationale = "Change words near a known category."
    else:
        kind = "unrelated"
        rationale = "No tool, launch, or change signal found."

    confidence = 0.45
    if tool is not None:
        confidence += 0.2
    if category_hits >= 2:
        confidence += 0.1
    if kind == "unrelated":
        confidence = 0.6 if off_topic else 0.4
    elif new_hits or update_hits:
        confidence += 0.1

    return Result(
        kind=kind,
        category=category_name or "General Assistant",
        tool_name=tool_name,
        confidence=round(min(0.95, confidence), 2),
        rationale=rationale,
        model="rules",
    )


SYSTEM_PROMPT = (
    "You classify AI news for a student tool directory. "
    "Reply with one JSON object and nothing else. Fields: "
    'kind ("new_tool" if the story launches a tool that is not in the known list, '
    '"update" if it changes a known tool, otherwise "unrelated"), '
    'tool_name (product name, or ""), '
    "category (one name from the given list), "
    "confidence (0 to 1), rationale (one short sentence)."
)


def classify(headline: str, categories: list, tools: list) -> Result:
    """LLM classification first, rules as the fallback."""
    rules = classify_rules(headline, categories, tools)
    if not llm.enabled():
        return rules

    category_names = [category.name for category in categories]
    known_tools = [tool.name for tool in tools]
    answer = llm.chat_json(
        SYSTEM_PROMPT,
        (
            f"Categories: {', '.join(category_names)}\n"
            f"Known tools: {', '.join(known_tools)}\n"
            f"Headline: {headline}"
        ),
    )
    if not answer:
        return rules

    kind = str(answer.get("kind", "")).strip().lower()
    category = str(answer.get("category", "")).strip()
    if kind not in KINDS or category not in category_names:
        return rules

    try:
        confidence = max(0.0, min(1.0, float(answer.get("confidence", 0.6))))
    except (TypeError, ValueError):
        confidence = 0.6

    return Result(
        kind=kind,
        category=category,
        tool_name=str(answer.get("tool_name") or rules.tool_name or "").strip()[:120],
        confidence=round(confidence, 2),
        rationale=str(answer.get("rationale") or rules.rationale)[:500],
        model=llm.model_name(),
    )
