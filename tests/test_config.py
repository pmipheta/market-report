import os

import pytest

from app.config import ConfigError, load_settings

BASE = {
    "REPORT_TO_EMAIL": "user@example.com",
    "SMTP_HOST": "smtp.gmail.com",
    "SMTP_PORT": "587",
    "SMTP_USER": "user@example.com",
    "SMTP_APP_PASSWORD": "app-password",
    "FINNHUB_API_KEY": "finnhub-key",
    "LLM_BASE_URL": "https://llm.example/v1/",
    "LLM_API_KEY": "llm-key",
    "LLM_MODEL": "model-x",
}


@pytest.fixture
def clean_env():
    saved = dict(os.environ)
    for key in BASE:
        os.environ.pop(key, None)
    os.environ.pop("LOG_LEVEL", None)
    yield
    os.environ.clear()
    os.environ.update(saved)


def _write_env(tmp_path, values):
    path = tmp_path / ".env"
    path.write_text("\n".join(f"{key}={value}" for key, value in values.items()), encoding="utf-8")
    return path


def test_load_settings_parses_and_normalises(tmp_path, clean_env):
    env = _write_env(tmp_path, BASE)

    settings = load_settings(env)

    assert settings.report_to == "user@example.com"
    assert settings.smtp_port == 587
    assert settings.llm_base_url == "https://llm.example/v1"  # trailing slash removed
    assert settings.log_level == "INFO"


def test_missing_required_setting_raises(tmp_path, clean_env):
    values = dict(BASE)
    del values["FINNHUB_API_KEY"]
    env = _write_env(tmp_path, values)

    with pytest.raises(ConfigError) as excinfo:
        load_settings(env)

    assert "FINNHUB_API_KEY" in str(excinfo.value)


def test_non_numeric_port_raises(tmp_path, clean_env):
    values = dict(BASE, SMTP_PORT="not-a-number")
    env = _write_env(tmp_path, values)

    with pytest.raises(ConfigError, match="SMTP_PORT"):
        load_settings(env)
