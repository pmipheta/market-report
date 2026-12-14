"""US market calendar helpers (NYSE) to skip holidays and stale data."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import exchange_calendars as xcals
import pandas as pd

# At 07:00 Asia/Bangkok the previous US session closed 11-12 hours earlier.
MAX_SESSION_AGE_HOURS = 24.0

_calendar = None


def _xnys():
    global _calendar
    if _calendar is None:
        _calendar = xcals.get_calendar("XNYS")
    return _calendar


def last_closed_session(now_utc: datetime) -> tuple[date, datetime]:
    """Return (session_date, close_time_utc) of the most recently closed NYSE session."""
    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    now = pd.Timestamp(now_utc).tz_convert("UTC")
    cal = _xnys()

    # exchange_calendars expects timezone-naive dates for range queries.
    naive = now.tz_convert(None)
    start = (naive - pd.Timedelta(days=14)).normalize()
    end = (naive + pd.Timedelta(days=1)).normalize()
    sessions = cal.sessions_in_range(start, end)

    closed: list[tuple[pd.Timestamp, pd.Timestamp]] = []
    for session in sessions:
        close = cal.session_close(session)
        if close <= now:
            closed.append((session, close))

    if not closed:
        raise RuntimeError("no closed NYSE session found in the last 14 days")

    session, close = closed[-1]
    return session.date(), close.to_pydatetime()


def should_send_report(
    now_utc: datetime,
    data_date: date,
    max_age_hours: float = MAX_SESSION_AGE_HOURS,
) -> tuple[bool, str]:
    """Decide whether today's run should send a report.

    Skips when the latest market data is not the most recent closed session
    (e.g. data not updated yet) or when that session closed more than
    `max_age_hours` ago (e.g. Monday was a US market holiday, so the last
    session is Friday's and was already reported).
    """
    session_date, close_time = last_closed_session(now_utc)

    if data_date != session_date:
        return False, f"latest data date {data_date} != last closed session {session_date}"

    if now_utc.tzinfo is None:
        now_utc = now_utc.replace(tzinfo=timezone.utc)
    age_hours = (now_utc - close_time).total_seconds() / 3600.0
    if age_hours > max_age_hours:
        return False, (
            f"last closed session {session_date} ended {age_hours:.1f}h ago "
            f"(> {max_age_hours:g}h, likely a US market holiday)"
        )

    return True, f"session {session_date} closed {age_hours:.1f}h ago"
