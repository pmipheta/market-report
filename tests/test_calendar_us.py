from datetime import date, datetime, timezone

from app.calendar_us import last_closed_session, should_send_report


def test_last_closed_session_after_monday_close():
    # Tuesday 2026-12-15 00:00 UTC = Monday 19:00 ET (market closed at 16:00 ET)
    now = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)

    session_date, close_time = last_closed_session(now)

    assert session_date == date(2026, 12, 14)
    assert close_time < now


def test_should_send_when_session_just_closed():
    now = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)

    send, reason = should_send_report(now, date(2026, 12, 14))

    assert send is True
    assert "2026-12-14" in reason


def test_should_skip_when_data_date_is_stale():
    now = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)

    send, reason = should_send_report(now, date(2026, 12, 10))

    assert send is False
    assert "!=" in reason


def test_should_skip_after_christmas_holiday():
    # Saturday 2026-12-26 00:00 UTC = Friday 19:00 ET; Friday 25 Dec was a holiday,
    # so the last closed session is Thursday 24 Dec and is already >24h old.
    now = datetime(2026, 12, 26, 0, 0, tzinfo=timezone.utc)

    session_date, _ = last_closed_session(now)
    send, reason = should_send_report(now, session_date)

    assert session_date == date(2026, 12, 24)
    assert send is False
    assert "holiday" in reason
