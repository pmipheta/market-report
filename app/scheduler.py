"""In-container scheduler: runs the report at 07:00 Asia/Bangkok, Tue-Sat."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

ICT = ZoneInfo("Asia/Bangkok")
RUN_HOUR = 7
RUN_WEEKDAYS = frozenset({1, 2, 3, 4, 5})  # Tuesday..Saturday (Monday = 0)
CATCH_UP_BEFORE_HOUR = 12
MAX_SLEEP_SECONDS = 60.0

log = logging.getLogger(__name__)


def next_run_at(
    now: datetime,
    hour: int = RUN_HOUR,
    weekdays: frozenset[int] = RUN_WEEKDAYS,
) -> datetime:
    """Return the next scheduled run time (timezone-aware, Asia/Bangkok)."""
    local = now.astimezone(ICT)
    candidate = local.replace(hour=hour, minute=0, second=0, microsecond=0)
    if candidate <= local:
        candidate += timedelta(days=1)
    while candidate.weekday() not in weekdays:
        candidate += timedelta(days=1)
    return candidate


def should_catch_up(
    now: datetime,
    hour: int = RUN_HOUR,
    weekdays: frozenset[int] = RUN_WEEKDAYS,
) -> bool:
    """True when the scheduler restarted late on a scheduled morning."""
    local = now.astimezone(ICT)
    return local.weekday() in weekdays and hour <= local.hour < CATCH_UP_BEFORE_HOUR


def _wait_until(
    target: datetime,
    now_fn: Callable[[], datetime],
    sleep_fn: Callable[[float], None],
) -> None:
    while True:
        remaining = (target - now_fn()).total_seconds()
        if remaining <= 0:
            return
        sleep_fn(min(remaining, MAX_SLEEP_SECONDS))


def _safe_run(job: Callable[[], object]) -> None:
    try:
        job()
    except Exception:  # noqa: BLE001 - keep the scheduler alive
        log.exception("scheduled job failed")


def run_forever(
    job: Callable[[], object],
    now_fn: Callable[[], datetime] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    *,
    catch_up: bool = True,
    on_next: Callable[[datetime], None] | None = None,
) -> None:
    """Run `job` at 07:00 Asia/Bangkok, Tuesday to Saturday, forever."""
    now_fn = now_fn or (lambda: datetime.now(timezone.utc))

    if catch_up and should_catch_up(now_fn()):
        log.info("scheduler restarted late; running catch-up job now")
        _safe_run(job)

    while True:
        target = next_run_at(now_fn())
        log.info("next scheduled run: %s", target.isoformat())
        if on_next is not None:
            on_next(target)
        _wait_until(target, now_fn, sleep_fn)
        _safe_run(job)
