"""LLM client for any OpenAI-compatible chat API, plus the offline fallback.

Objectives 2 and 4 need a language model: one for classification, one for
the two-sentence summaries. Set LLM_API_KEY (and optionally LLM_BASE_URL and
LLM_MODEL) in .env. Without a key the caller gets None and the rule-based
fallback runs, so the app never crashes in a demo.
"""

import json
import re

import httpx

from . import config


def enabled() -> bool:
    return config.llm_enabled()


def model_name() -> str:
    return config.llm_name()


def _post(messages: list[dict], json_mode: bool = False, temperature: float = 0.2) -> str | None:
    """Call the chat completions endpoint. Return None on any problem."""
    if not enabled():
        return None
    payload = {
        "model": config.LLM_MODEL,
        "messages": messages,
        "temperature": temperature,
    }
    if json_mode:
        payload["response_format"] = {"type": "json_object"}
    try:
        response = httpx.post(
            f"{config.LLM_BASE_URL}/chat/completions",
            headers={
                "Authorization": f"Bearer {config.LLM_API_KEY}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=config.LLM_TIMEOUT,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]
    except Exception:
        return None


def chat_json(system: str, user: str) -> dict | None:
    """Ask for a JSON object. Return None if the model is off or fails."""
    raw = _post(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        json_mode=True,
        temperature=0.0,
    )
    if not raw:
        return None
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            return None
        try:
            return json.loads(match.group(0))
        except json.JSONDecodeError:
            return None


def chat_text(system: str, user: str) -> str | None:
    """Ask for short plain text. Return None if the model is off or fails."""
    return _post(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        temperature=0.3,
    )


def two_sentences(text: str) -> str:
    """Keep only the first two sentences of a text block."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip())
    if not cleaned:
        return ""
    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    kept = [part.strip() for part in parts if part.strip()][:2]
    result = " ".join(kept)
    if result and result[-1] not in ".!?":
        result += "."
    return result
