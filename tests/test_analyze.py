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


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict | None = None):
        self.status_code = status_code
        self._payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise analyze.requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def test_call_model_retries_on_server_error(monkeypatch):
    calls = {"count": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["count"] += 1
        if calls["count"] == 1:
            return _FakeResponse(503)
        return _FakeResponse(200, {"choices": [{"message": {"content": "ok"}}]})

    monkeypatch.setattr(analyze.requests, "post", fake_post)
    monkeypatch.setattr(analyze.time, "sleep", lambda _seconds: None)

    assert analyze._call_model(SETTINGS, [], "session-1") == "ok"
    assert calls["count"] == 2


def test_call_model_gives_up_after_three_attempts(monkeypatch):
    calls = {"count": 0}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls["count"] += 1
        return _FakeResponse(500)

    monkeypatch.setattr(analyze.requests, "post", fake_post)
    monkeypatch.setattr(analyze.time, "sleep", lambda _seconds: None)

    with pytest.raises(AnalysisError, match="3 attempts"):
        analyze._call_model(SETTINGS, [], "session-2")

    assert calls["count"] == 3


def test_call_model_sends_json_mode_and_session_header(monkeypatch):
    captured: dict = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.update(url=url, headers=headers, body=json, timeout=timeout)
        return _FakeResponse(200, {"choices": [{"message": {"content": "{}"}}]})

    monkeypatch.setattr(analyze.requests, "post", fake_post)

    analyze._call_model(SETTINGS, [{"role": "user", "content": "hi"}], "sess-abc")

    assert captured["url"] == "https://example.com/v1/chat/completions"
    assert captured["headers"]["x-opencode-session"] == "sess-abc"
    assert captured["headers"]["Authorization"] == "Bearer x"
    assert captured["body"]["model"] == "test-model"
    assert captured["body"]["response_format"] == {"type": "json_object"}
    assert captured["timeout"] == analyze.REQUEST_TIMEOUT


def test_analyze_retries_when_model_output_is_not_json(monkeypatch):
    calls = {"count": 0}

    def not_json(settings, messages, session_id):
        calls["count"] += 1
        return "I think the market fell because of news."

    monkeypatch.setattr(analyze, "_call_model", not_json)

    with pytest.raises(AnalysisError):
        analyze.analyze(SNAPSHOT, ITEMS, SETTINGS)

    assert calls["count"] == analyze.MAX_ATTEMPTS
