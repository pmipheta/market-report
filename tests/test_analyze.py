from datetime import date, datetime, timezone

import pytest

from app import analyze
from app.analyze import AnalysisError, _extract_json, _parse_analysis, build_messages
from app.config import Settings
from app.market import MarketSnapshot
from app.news import NewsItem

SNAPSHOT = MarketSnapshot(
    data_date=date(2026, 12, 14),
    sp500_close=7015.04,
    sp500_change_pct=0.62,
    vix_close=24.07,
    vix_change_pct=-3.1,
    vol_20d_pct=11.4,
    vol_percentile=38.0,
)

ITEMS = [
    NewsItem(
        title="Stocks rise on rate-cut hopes",
        url="https://example.com/1",
        source="Reuters",
        published_at=datetime(2026, 12, 14, 15, 0, tzinfo=timezone.utc),
    ),
    NewsItem(
        title="Oil jumps on supply concerns",
        url="https://example.com/2",
        source="CNBC",
        published_at=datetime(2026, 12, 14, 16, 0, tzinfo=timezone.utc),
    ),
]

SETTINGS = Settings(
    report_to="a@example.com",
    smtp_host="smtp.example.com",
    smtp_port=587,
    smtp_user="a@example.com",
    smtp_password="x",
    finnhub_api_key="x",
    llm_base_url="https://example.com/v1",
    llm_api_key="x",
    llm_model="test-model",
)


def test_build_messages_contains_facts_and_news():
    messages = build_messages(SNAPSHOT, ITEMS)

    assert messages[0]["role"] == "system"
    user = messages[1]["content"]
    assert "2026-12-14" in user
    assert "+0.62%" in user
    assert "11.40%" in user
    assert "Stocks rise on rate-cut hopes" in user
    assert "https://example.com/1" in user
    assert "Do not give buy/sell advice" in messages[0]["content"]


def test_extract_json_handles_fences_and_prose():
    assert _extract_json('```json\n{"no_clear_cause": true, "causes": []}\n```') == {
        "no_clear_cause": True,
        "causes": [],
    }
    assert _extract_json('Here is the JSON: {"causes": []}')["causes"] == []

    with pytest.raises(AnalysisError):
        _extract_json("no json here")


def test_parse_analysis_validates_source_index():
    payload = {
        "no_clear_cause": False,
        "causes": [
            {"text": "Rate-cut hopes lifted stocks.", "source_index": 1},
            {"text": "Bad index should be dropped.", "source_index": 99},
            {"text": "Missing index.", "source_index": "1"},
        ],
    }

    result = _parse_analysis(payload, ITEMS, raw="{}")

    assert len(result.causes) == 1
    assert result.causes[0].item.url == "https://example.com/1"
    assert result.no_clear_cause is False


def test_parse_analysis_no_causes_means_no_clear_cause():
    result = _parse_analysis({"no_clear_cause": False, "causes": []}, ITEMS, raw="{}")

    assert result.causes == []
    assert result.no_clear_cause is True


def test_analyze_uses_model_json(monkeypatch):
    monkeypatch.setattr(
        analyze,
        "_call_model",
        lambda settings, messages, session_id: '{"no_clear_cause": false, "causes": [{"text": "Oil jumped.", "source_index": 2}]}',
    )

    result = analyze.analyze(SNAPSHOT, ITEMS, SETTINGS, session_id="test")

    assert len(result.causes) == 1
    assert result.causes[0].text == "Oil jumped."
    assert result.causes[0].item.source == "CNBC"


def test_analyze_without_news_skips_model(monkeypatch):
    def _boom(*args, **kwargs):
        raise AssertionError("model should not be called without news")

    monkeypatch.setattr(analyze, "_call_model", _boom)

    result = analyze.analyze(SNAPSHOT, [], SETTINGS)

    assert result.no_clear_cause is True
    assert result.causes == []
