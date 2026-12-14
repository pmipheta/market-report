"""Email delivery with retries and a short failure notification."""

from __future__ import annotations

import logging
import smtplib
import ssl
import time
from email.message import EmailMessage

from .config import Settings

log = logging.getLogger(__name__)

SMTP_TIMEOUT = 30
DEFAULT_ATTEMPTS = 3


def _send_once(settings: Settings, subject: str, body: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.smtp_user
    message["To"] = settings.report_to
    message.set_content(body)

    context = ssl.create_default_context()
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=SMTP_TIMEOUT) as server:
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()
        server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)


def send_email(
    settings: Settings,
    subject: str,
    body: str,
    attempts: int = DEFAULT_ATTEMPTS,
) -> None:
    last_error: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            _send_once(settings, subject, body)
            log.info("email sent to %s (attempt %d)", settings.report_to, attempt)
            return
        except (smtplib.SMTPException, OSError) as exc:
            last_error = exc
            log.warning("email attempt %d/%d failed: %s", attempt, attempts, exc)
            if attempt < attempts:
                time.sleep(2 ** attempt)

    raise RuntimeError(f"email delivery failed after {attempts} attempts: {last_error}")


def send_error(settings: Settings, stage: str, error: BaseException) -> None:
    """Send a short failure message (best effort, never raises)."""
    subject = "market-report: run failed"
    body = (
        f"The daily market report did not complete.\n\n"
        f"Stage: {stage}\n"
        f"Error: {type(error).__name__}: {error}\n\n"
        f"Check the VPS log: ~/market-report/logs/market-report.log"
    )
    try:
        send_email(settings, subject, body, attempts=1)
    except Exception:  # noqa: BLE001 - best effort only
        log.exception("could not send failure email")
