"""Objective 3: personalized ranking by interest, recency, and novelty."""

from datetime import datetime

WEIGHTS = {"interest": 0.45, "recency": 0.30, "novelty": 0.25}
HALF_LIFE_DAYS = 10.0


def interest_score(category_id: int, interests: dict[int, float]) -> float:
    """1.0 for the student's top interest, less for weaker ones."""
    if not interests:
        return 0.3
    top = max(interests.values()) or 1.0
    return round(interests.get(category_id, 0.0) / top, 4)


def recency_score(published_at: datetime, now: datetime, half_life: float = HALF_LIFE_DAYS) -> float:
    """Fresh news scores near 1.0. The score halves every half_life days."""
    days = max(0.0, (now - published_at).total_seconds() / 86400.0)
    return round(0.5 ** (days / half_life), 4)


def novelty_score(kind: str, update_count: int, first_seen_at: datetime | None,
                  now: datetime, fresh_days: int = 60) -> float:
    """A brand-new tool beats a small update. Rare updates score higher."""
    base = {"new_tool": 1.0, "update": 0.6}.get(kind, 0.3)
    if update_count <= 1:
        base += 0.15
    if first_seen_at is not None:
        age = max(0.0, (now - first_seen_at).total_seconds() / 86400.0)
        if age <= fresh_days:
            base += 0.1
    return round(min(1.0, base), 4)


def rank_updates(rows: list[dict], interests: dict[int, float], now: datetime) -> list[dict]:
    """Score and sort updates. Each row needs tool, update, and counts."""
    ranked = []
    for row in rows:
        tool = row["tool"]
        update = row["update"]
        interest = interest_score(tool.category_id, interests)
        recency = recency_score(update.published_at, now)
        novelty = novelty_score(
            update.kind, row["update_count"], tool.first_seen_at, now
        )
        score = (
            WEIGHTS["interest"] * interest
            + WEIGHTS["recency"] * recency
            + WEIGHTS["novelty"] * novelty
        )
        ranked.append({
            **row,
            "interest_score": interest,
            "recency_score": recency,
            "novelty_score": novelty,
            "score": round(score, 4),
        })
    ranked.sort(key=lambda item: item["score"], reverse=True)
    return ranked
