"""LLM analysis: pick up to 3 likely causes, citing only provided news."""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any, Sequence

import requests

from .config import Settings
from .market import MarketSnapshot
from .news import NewsItem

log = logging.getLogger(__name__)

REQUEST_TIMEOUT = 90
MAX_ATTEMPTS = 3
MAX_NEWS_IN_PROMPT = 30
MAX_CAUSES = 3

SYSTEM_PROMPT = (
    "You are a careful financial-news analyst writing a short daily market note. "
    "You MUST use only the numbered news items supplied by the user. "
    "Never invent facts, sources, links, or dates. "
    "Do not give buy/sell advice, price targets, or predictions. "
    "Label your output as interpretation, not fact. "
    "If the provided news does not clearly explain the market move, say so explicitly."
)


@dataclass(frozen=True)
class Cause:
    text: str
    item: NewsItem


@dataclass(frozen=True)
class Analysis:
    causes: list[Cause]
    no_clear_cause: bool
    raw: str = ""


class AnalysisError(RuntimeError):
    """Raised when the model response cannot be used."""


def build_messages(snapshot: MarketSnapshot, items: Sequence[NewsItem]) -> list[dict[str, str]]:
    direction = "up" if snapshot.sp500_change_pct >= 0 else "down"
    facts = (
        f"Market data date: {snapshot.data_date.isoformat()} (US close)\n"
        f"S&P 500 close: {snapshot.sp500_close:.2f} ({snapshot.sp500_change_pct:+.2f}%, {direction})\n"
        f"VIX close: {snapshot.vix_close:.2f} ({snapshot.vix_change_pct:+.2f}%)\n"
        f"20-day annualized volatility: {snapshot.vol_20d_pct:.2f}%\n"
        f"Volatility percentile over the past year: {snapshot.vol_percentile:.1f}"
    )

    news_lines = []
    for index, item in enumerate(items[:MAX_NEWS_IN_PROMPT], start=1):
        news_lines.append(
            f"{index}. [{item.source}] {item.published_iso()} — {item.title}\n"
            f"   url: {item.url}"
        )
    news_block = "\n".join(news_lines) if news_lines else "(no news items available)"

    instructions = (
        "Task: identify up to 3 likely causes for the S&P 500 move and/or the current "
        "volatility level, using ONLY the numbered news items above.\n"
        "Rules:\n"
        "- Each cause must cite exactly one news item by its number.\n"
        "- Keep each cause to 1-2 sentences, in English.\n"
        "- Do not mention anything that is not in the cited item.\n"
        "- Do not give advice or predictions.\n"
        "- If nothing clearly explains the move, return no_clear_cause = true and an empty list.\n"
        "- If the move is small (within about +/-0.3%) and no item is clearly relevant, "
        "prefer no_clear_cause = true.\n\n"
        "Respond with ONLY this JSON object (no markdown, no commentary):\n"
        '{"no_clear_cause": false, "causes": [{"text": "...", "source_index": 1}]}'
    )

    user_content = f"FACTS\n{facts}\n\nNEWS ITEMS (last 24 hours)\n{news_block}\n\n{instructions}"

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise AnalysisError("model response did not contain JSON")
        try:
            return json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AnalysisError(f"invalid JSON from model: {exc}") from exc


def _parse_analysis(payload: dict[str, Any], items: Sequence[NewsItem], raw: str) -> Analysis:
    causes_raw = payload.get("causes") or []
    if not isinstance(causes_raw, list):
        raise AnalysisError("'causes' must be a list")

    causes: list[Cause] = []
    for entry in causes_raw[:MAX_CAUSES]:
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("text", "")).strip()
        index = entry.get("source_index")
        if not text or not isinstance(index, int):
            continue
        if not 1 <= index <= min(len(items), MAX_NEWS_IN_PROMPT):
            continue
        causes.append(Cause(text=text[:500], item=items[index - 1]))

    no_clear = bool(payload.get("no_clear_cause", False)) or not causes
    return Analysis(causes=causes, no_clear_cause=no_clear, raw=raw)


def _call_model(
    settings: Settings,
    messages: list[dict[str, str]],
    session_id: str,
) -> str:
    url = f"{settings.llm_base_url}/chat/completions"
    headers = {
        "Authorization": f"Bearer {settings.llm_api_key}",
        "Content-Type": "application/json",
        "User-Agent": "market-report/0.1",
        "x-opencode-session": session_id,
    }
    body = {
        "model": settings.llm_model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 1200,
        "response_format": {"type": "json_object"},
    }

    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            response = requests.post(
                url, headers=headers, json=body, timeout=REQUEST_TIMEOUT
            )
            if response.status_code in (408, 429) or response.status_code >= 500:
                raise AnalysisError(f"model HTTP {response.status_code}")
            response.raise_for_status()
            payload = response.json()
            return payload["choices"][0]["message"]["content"]
        except (requests.RequestException, KeyError, ValueError, AnalysisError) as exc:
            last_error = exc
            log.warning("llm attempt %d/%d failed: %s", attempt, MAX_ATTEMPTS, exc)
            if attempt < MAX_ATTEMPTS:
                time.sleep(2 ** attempt)

    raise AnalysisError(f"model call failed after {MAX_ATTEMPTS} attempts: {last_error}")


def analyze(
    snapshot: MarketSnapshot,
    items: Sequence[NewsItem],
    settings: Settings,
    session_id: str | None = None,
) -> Analysis:
    if not items:
        return Analysis(causes=[], no_clear_cause=True)

    session_id = session_id or f"market-report-{uuid.uuid4()}"
    messages = build_messages(snapshot, items)

    last_error: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            raw = _call_model(settings, messages, session_id)
            payload = _extract_json(raw)
            return _parse_analysis(payload, items, raw)
        except AnalysisError as exc:
            last_error = exc
            log.warning("analysis parse attempt %d/%d failed: %s", attempt, MAX_ATTEMPTS, exc)

    raise AnalysisError(f"could not parse model output: {last_error}")
