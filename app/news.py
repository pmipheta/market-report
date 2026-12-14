"""News collection: Finnhub first, RSS feeds as a fallback."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

import feedparser
import requests

log = logging.getLogger(__name__)

NEWS_WINDOW_HOURS = 24
MAX_ITEMS = 40
USER_AGENT = "market-report/0.1 (+https://github.com/)"
HTTP_TIMEOUT = 20

RSS_FEEDS = {
    "Fox Business (markets)": "https://moxie.foxbusiness.com/google-publisher/markets.xml",
    "Fox Business (latest)": "https://moxie.foxbusiness.com/google-publisher/latest.xml",
    "MarketWatch (top)": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
    "NYT (business)": "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml",
    "BBC (business)": "https://feeds.bbci.co.uk/news/business/rss.xml",
}


@dataclass(frozen=True)
class NewsItem:
    title: str
    url: str
    source: str
    published_at: datetime
    summary: str = ""

    def published_iso(self) -> str:
        return self.published_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _clean(text: str | None, limit: int) -> str:
    if not text:
        return ""
    collapsed = " ".join(str(text).split())
    return collapsed[:limit]


def _from_finnhub(api_key: str, now: datetime) -> list[NewsItem]:
    try:
        response = requests.get(
            "https://finnhub.io/api/v1/news",
            params={"category": "general", "token": api_key},
            headers={"User-Agent": USER_AGENT},
            timeout=HTTP_TIMEOUT,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        log.warning("finnhub news failed: %s", exc)
        return []

    if not isinstance(payload, list):
        log.warning("finnhub news returned unexpected payload")
        return []

    items: list[NewsItem] = []
    for row in payload:
        title = _clean(row.get("headline"), 300)
        url = (row.get("url") or "").strip()
        timestamp = row.get("datetime")
        if not title or not url or not isinstance(timestamp, (int, float)):
            continue
        items.append(
            NewsItem(
                title=title,
                url=url,
                source=_clean(row.get("source") or "Finnhub", 60),
                published_at=datetime.fromtimestamp(timestamp, tz=timezone.utc),
                summary=_clean(row.get("summary"), 400),
            )
        )

    log.info("finnhub: %d items", len(items))
    return items


def _from_rss(now: datetime) -> list[NewsItem]:
    items: list[NewsItem] = []

    for name, url in RSS_FEEDS.items():
        try:
            response = requests.get(
                url, headers={"User-Agent": USER_AGENT}, timeout=HTTP_TIMEOUT
            )
            response.raise_for_status()
            parsed = feedparser.parse(response.content)
        except requests.RequestException as exc:
            log.warning("rss %s failed: %s", name, exc)
            continue

        for entry in parsed.get("entries", []):
            published = entry.get("published_parsed") or entry.get("updated_parsed")
            if not published:
                continue
            published_at = datetime(*published[:6], tzinfo=timezone.utc)
            title = _clean(entry.get("title"), 300)
            link = (entry.get("link") or "").strip()
            if not title or not link:
                continue
            items.append(
                NewsItem(
                    title=title,
                    url=link,
                    source=name,
                    published_at=published_at,
                    summary=_clean(entry.get("summary"), 400),
                )
            )

        log.info("rss %s: %d entries", name, len(parsed.get("entries", [])))

    return items


def _dedupe(items: Iterable[NewsItem]) -> list[NewsItem]:
    seen_urls: set[str] = set()
    seen_titles: set[str] = set()
    result: list[NewsItem] = []

    for item in items:
        url_key = item.url.split("?")[0].rstrip("/").lower()
        title_key = item.title.lower()
        if url_key in seen_urls or title_key in seen_titles:
            continue
        seen_urls.add(url_key)
        seen_titles.add(title_key)
        result.append(item)

    return result


def collect_news(
    finnhub_api_key: str,
    now: datetime | None = None,
    window_hours: int = NEWS_WINDOW_HOURS,
    max_items: int = MAX_ITEMS,
) -> list[NewsItem]:
    """Return recent news items, newest first, deduplicated and windowed."""
    now = _as_utc(now or datetime.now(timezone.utc))
    cutoff = now - timedelta(hours=window_hours)

    items = _from_finnhub(finnhub_api_key, now)
    if len(items) < 10:
        log.info("finnhub returned few items, adding RSS")
        items.extend(_from_rss(now))

    recent = [item for item in items if cutoff <= _as_utc(item.published_at) <= now + timedelta(minutes=5)]
    unique = _dedupe(recent)
    unique.sort(key=lambda item: item.published_at, reverse=True)

    log.info(
        "news: %d total, %d within %dh, %d after dedupe",
        len(items),
        len(recent),
        window_hours,
        len(unique),
    )
    return unique[:max_items]
