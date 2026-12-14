from datetime import date, datetime, timezone

from app.analyze import Analysis, Cause
from app.market import MarketSnapshot
from app.news import NewsItem
from app.report import render

SNAPSHOT = MarketSnapshot(
    data_date=date(2026, 12, 14),
    sp500_close=7015.04,
    sp500_change_pct=0.62,
    vix_close=24.07,
    vix_change_pct=-3.1,
    vol_20d_pct=11.4,
    vol_percentile=38.0,
)
ITEM = NewsItem(
    title="Stocks rise on rate-cut hopes",
    url="https://example.com/1",
    source="Reuters",
    published_at=datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc),
)
NOW = datetime(2026, 12, 14, 23, 0, tzinfo=timezone.utc)  # 06:00 ICT 2026-12-15


def test_render_contains_facts_and_citations():
    analysis = Analysis(causes=[Cause(text="Rate-cut hopes lifted stocks.", item=ITEM)], no_clear_cause=False)

    subject, body = render(SNAPSHOT, analysis, NOW)

    assert "2026-12-15" in subject
    assert "2026-12-14" in body
    assert "ขึ้น 0.62%" in body
    assert "ความผันผวน 20 วัน" in body and "11.40%" in body
    assert "percentile 38" in body
    assert "VIX: 24.07" in body
    assert "Rate-cut hopes lifted stocks." in body
    assert "Source: Reuters" in body
    assert "https://example.com/1" in body
    assert "not investment advice" in body.lower()


def test_render_handles_no_clear_cause():
    analysis = Analysis(causes=[], no_clear_cause=True)

    _, body = render(SNAPSHOT, analysis, NOW)

    assert "No clear cause identified from the last 24 hours of news." in body
    assert "INTERPRETATION" in body


def test_render_negative_move_uses_thai_down():
    down = MarketSnapshot(
        data_date=date(2026, 12, 14),
        sp500_close=7000.0,
        sp500_change_pct=-1.25,
        vix_close=26.0,
        vix_change_pct=5.0,
        vol_20d_pct=14.0,
        vol_percentile=60.0,
    )

    _, body = render(down, Analysis(causes=[], no_clear_cause=True), NOW)

    assert "ลง 1.25%" in body
