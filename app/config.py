"""Configuration loaded from .env (never committed)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_PATH = ROOT / ".env"


@dataclass(frozen=True)
class Settings:
    report_to: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    finnhub_api_key: str
    llm_base_url: str
    llm_api_key: str
    llm_model: str
    log_level: str = "INFO"


class ConfigError(RuntimeError):
    """Raised when required settings are missing."""


def load_settings(env_path: Path | str = DEFAULT_ENV_PATH) -> Settings:
    load_dotenv(env_path, override=True)

    values = {
        "REPORT_TO_EMAIL": os.getenv("REPORT_TO_EMAIL", "").strip(),
        "SMTP_HOST": os.getenv("SMTP_HOST", "").strip(),
        "SMTP_PORT": os.getenv("SMTP_PORT", "587").strip(),
        "SMTP_USER": os.getenv("SMTP_USER", "").strip(),
        "SMTP_APP_PASSWORD": os.getenv("SMTP_APP_PASSWORD", "").strip(),
        "FINNHUB_API_KEY": os.getenv("FINNHUB_API_KEY", "").strip(),
        "LLM_BASE_URL": os.getenv("LLM_BASE_URL", "").strip().rstrip("/"),
        "LLM_API_KEY": os.getenv("LLM_API_KEY", "").strip(),
        "LLM_MODEL": os.getenv("LLM_MODEL", "").strip(),
    }

    missing = [key for key, value in values.items() if not value]
    if missing:
        raise ConfigError(f"missing settings: {', '.join(missing)}")

    try:
        smtp_port = int(values["SMTP_PORT"])
    except ValueError as exc:
        raise ConfigError("SMTP_PORT must be a number") from exc

    return Settings(
        report_to=values["REPORT_TO_EMAIL"],
        smtp_host=values["SMTP_HOST"],
        smtp_port=smtp_port,
        smtp_user=values["SMTP_USER"],
        smtp_password=values["SMTP_APP_PASSWORD"],
        finnhub_api_key=values["FINNHUB_API_KEY"],
        llm_base_url=values["LLM_BASE_URL"],
        llm_api_key=values["LLM_API_KEY"],
        llm_model=values["LLM_MODEL"],
        log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
    )
