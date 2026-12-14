from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from app import scheduler

ICT = ZoneInfo("Asia/Bangkok")


class _Stop(BaseException):
    """Raised by fake jobs to break out of the infinite loop."""


def test_next_run_same_day_before_seven():
    now = datetime(2026, 12, 15, 6, 30, tzinfo=ICT)  # Tuesday 06:30

    assert scheduler.next_run_at(now) == datetime(2026, 12, 15, 7, 0, tzinfo=ICT)


def test_next_run_moves_to_next_day_after_seven():
    now = datetime(2026, 12, 15, 7, 1, tzinfo=ICT)  # Tuesday just after the run

    assert scheduler.next_run_at(now) == datetime(2026, 12, 16, 7, 0, tzinfo=ICT)


def test_next_run_skips_sunday_and_monday():
    # Saturday 2026-12-19 after 07:00 -> next is Tuesday 2026-12-22
    now = datetime(2026, 12, 19, 8, 0, tzinfo=ICT)

    nxt = scheduler.next_run_at(now)

    assert nxt == datetime(2026, 12, 22, 7, 0, tzinfo=ICT)
    assert nxt.weekday() == 1  # Tuesday


def test_next_run_accepts_utc_input():
    now = datetime(2026, 12, 15, 0, 0, tzinfo=ZoneInfo("UTC"))  # 07:00 ICT Tuesday

    # Exactly at the scheduled time means "next occurrence", i.e. tomorrow.
    assert scheduler.next_run_at(now) == datetime(2026, 12, 16, 7, 0, tzinfo=ICT)


def test_should_catch_up_window():
    assert scheduler.should_catch_up(datetime(2026, 12, 15, 8, 0, tzinfo=ICT)) is True
    assert scheduler.should_catch_up(datetime(2026, 12, 15, 13, 0, tzinfo=ICT)) is False
    # Sunday is not a scheduled day
    assert scheduler.should_catch_up(datetime(2026, 12, 20, 8, 0, tzinfo=ICT)) is False


def test_run_forever_runs_job_at_scheduled_time():
    clock = {"now": datetime(2026, 12, 15, 6, 0, tzinfo=ICT)}  # Tuesday 06:00

    def now_fn():
        return clock["now"]

    def sleep_fn(seconds: float):
        assert seconds <= scheduler.MAX_SLEEP_SECONDS
        clock["now"] += timedelta(seconds=seconds)

    runs: list[datetime] = []

    def job():
        runs.append(clock["now"])
        raise _Stop()

    with pytest.raises(_Stop):
        scheduler.run_forever(job, now_fn=now_fn, sleep_fn=sleep_fn, catch_up=False)

    assert runs == [datetime(2026, 12, 15, 7, 0, tzinfo=ICT)]


def test_run_forever_catch_up_on_late_start():
    clock = {"now": datetime(2026, 12, 15, 8, 30, tzinfo=ICT)}  # late Tuesday morning
    runs: list[datetime] = []

    def job():
        runs.append(clock["now"])
        raise _Stop()

    with pytest.raises(_Stop):
        scheduler.run_forever(
            job,
            now_fn=lambda: clock["now"],
            sleep_fn=lambda _seconds: None,
        )

    assert runs == [datetime(2026, 12, 15, 8, 30, tzinfo=ICT)]


def test_wait_until_sleeps_in_bounded_chunks():
    from app.scheduler import _wait_until

    clock = {"now": datetime(2026, 12, 15, 6, 0, tzinfo=ICT)}
    target = datetime(2026, 12, 15, 7, 0, tzinfo=ICT)
    chunks: list[float] = []

    def sleep_fn(seconds: float):
        chunks.append(seconds)
        clock["now"] += timedelta(seconds=seconds)

    _wait_until(target, lambda: clock["now"], sleep_fn)

    assert clock["now"] == target
    assert sum(chunks) == 3600
    assert all(chunk <= scheduler.MAX_SLEEP_SECONDS for chunk in chunks)
    assert len(chunks) >= 60  # 3600s in <=60s chunks


def test_run_forever_survives_a_failing_run():
    clock = {"now": datetime(2026, 12, 15, 6, 0, tzinfo=ICT)}
    runs: list[datetime] = []

    def job():
        runs.append(clock["now"])
        if len(runs) == 1:
            raise RuntimeError("boom")
        raise _Stop()

    def sleep_fn(seconds: float):
        clock["now"] += timedelta(seconds=seconds)

    with pytest.raises(_Stop):
        scheduler.run_forever(job, now_fn=lambda: clock["now"], sleep_fn=sleep_fn, catch_up=False)

    assert len(runs) == 2
    assert runs[0] == datetime(2026, 12, 15, 7, 0, tzinfo=ICT)
    assert runs[1] == datetime(2026, 12, 16, 7, 0, tzinfo=ICT)


def test_run_forever_reports_the_next_scheduled_time():
    clock = {"now": datetime(2026, 12, 15, 6, 0, tzinfo=ICT)}
    seen: list[datetime] = []

    def job():
        raise _Stop()

    def sleep_fn(seconds: float):
        clock["now"] += timedelta(seconds=seconds)

    with pytest.raises(_Stop):
        scheduler.run_forever(
            job,
            now_fn=lambda: clock["now"],
            sleep_fn=sleep_fn,
            catch_up=False,
            on_next=seen.append,
        )

    assert seen == [datetime(2026, 12, 15, 7, 0, tzinfo=ICT)]
