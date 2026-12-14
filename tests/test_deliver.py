import smtplib

import pytest

from app import deliver
from app.config import Settings


def _settings() -> Settings:
    return Settings(
        report_to="user@example.com",
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_user="bot@example.com",
        smtp_password="secret",
        finnhub_api_key="k",
        llm_base_url="https://llm.example/v1",
        llm_api_key="llm",
        llm_model="model-x",
    )


class FakeSMTP:
    instances: list["FakeSMTP"] = []

    def __init__(self, host, port, timeout=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.calls: list = []
        self.message = None
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def ehlo(self):
        self.calls.append("ehlo")

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user, password))

    def send_message(self, message):
        self.message = message
        self.calls.append("send")


def test_send_once_builds_message_and_uses_tls(monkeypatch):
    FakeSMTP.instances.clear()
    monkeypatch.setattr(deliver.smtplib, "SMTP", FakeSMTP)

    deliver._send_once(_settings(), "Subject X", "Body Y")

    smtp = FakeSMTP.instances[-1]
    assert smtp.host == "smtp.example.com"
    assert smtp.port == 587
    assert "starttls" in smtp.calls
    assert ("login", "bot@example.com", "secret") in smtp.calls
    assert "send" in smtp.calls
    assert smtp.message["To"] == "user@example.com"
    assert smtp.message["From"] == "bot@example.com"
    assert smtp.message["Subject"] == "Subject X"
    assert smtp.message.get_content().strip() == "Body Y"


def test_send_email_retries_until_success(monkeypatch):
    attempts = {"count": 0}

    def flaky(settings, subject, body):
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise smtplib.SMTPServerDisconnected("bye")

    monkeypatch.setattr(deliver, "_send_once", flaky)
    monkeypatch.setattr(deliver.time, "sleep", lambda _seconds: None)

    deliver.send_email(_settings(), "s", "b")

    assert attempts["count"] == 3


def test_send_email_raises_after_all_attempts(monkeypatch):
    calls = {"count": 0}

    def always_fail(settings, subject, body):
        calls["count"] += 1
        raise OSError("network down")

    monkeypatch.setattr(deliver, "_send_once", always_fail)
    monkeypatch.setattr(deliver.time, "sleep", lambda _seconds: None)

    with pytest.raises(RuntimeError, match="3 attempts"):
        deliver.send_email(_settings(), "s", "b")

    assert calls["count"] == 3


def test_send_error_never_raises(monkeypatch):
    captured = {}

    def boom(settings, subject, body, attempts=1):
        captured["subject"] = subject
        captured["body"] = body
        captured["attempts"] = attempts
        raise OSError("mail down")

    monkeypatch.setattr(deliver, "send_email", boom)

    deliver.send_error(_settings(), "news", RuntimeError("boom"))  # must not raise

    assert captured["subject"] == "market-report: run failed"
    assert "news" in captured["body"]
    assert captured["attempts"] == 1
