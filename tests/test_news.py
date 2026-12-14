from datetime import datetime, timedelta, timezone

from app import news
from app.news import NewsItem


def _item(title: str, url: str, hours_ago: float, now: datetime, source: str = "Test") -> NewsItem:
    return NewsItem(
        title=title,
        url=url,
        source=source,
        published_at=now - timedelta(hours=hours_ago),
    )


def test_collect_news_filters_window_and_dedupes(monkeypatch):
    now = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
    items = [
        _item("Fresh one", "https://example.com/a", 2, now),
        _item("Old one", "https://example.com/b", 30, now),
        _item("Duplicate url", "https://example.com/a?utm=1", 1, now),
        _item("fresh ONE", "https://example.com/c", 3, now),  # duplicate title (case)
    ]

    monkeypatch.setattr(news, "_from_finnhub", lambda key, n: items)
    monkeypatch.setattr(news, "_from_rss", lambda n: [])

    result = news.collect_news("key", now=now)

    titles = [item.title for item in result]
    assert "Old one" not in titles
    assert len(result) == 1
    assert titles == ["Fresh one"]


def test_collect_news_falls_back_to_rss_when_finnhub_is_empty(monkeypatch):
    now = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
    rss_items = [_item("RSS story", "https://example.com/r", 1, now, source="RSS")]

    monkeypatch.setattr(news, "_from_finnhub", lambda key, n: [])
    monkeypatch.setattr(news, "_from_rss", lambda n: rss_items)

    result = news.collect_news("key", now=now)

    assert len(result) == 1
    assert result[0].source == "RSS"


def test_collect_news_newest_first(monkeypatch):
    now = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
    items = [
        _item("Older", "https://example.com/old", 10, now),
        _item("Newer", "https://example.com/new", 1, now),
    ]

    monkeypatch.setattr(news, "_from_finnhub", lambda key, n: items)
    monkeypatch.setattr(news, "_from_rss", lambda n: [])

    result = news.collect_news("key", now=now)

    assert [item.title for item in result] == ["Newer", "Older"]
