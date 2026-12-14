"""Entry point: fetch data, analyse news, send the daily email."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime, timezone

from . import analyze, calendar_us, deliver, market, metrics_server, news, report, state
from .config import ConfigError, Settings, load_settings
from .logging_setup import setup_logging

log = logging.getLogger("market-report")

STATS: dict = {"last_run": 0.0, "last_success": 0.0, "last_ok": False, "next_run": 0.0}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="market-report",
        description="Send a daily US market report by email.",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the report instead of sending it"
    )
    parser.add_argument(
        "--force", action="store_true", help="ignore the calendar and duplicate checks"
    )
    parser.add_argument(
        "--test-email", action="store_true", help="send a test email and exit"
    )
    parser.add_argument(
        "--schedule",
        action="store_true",
        help="run as a long-lived scheduler (07:00 Asia/Bangkok, Tue-Sat)",
    )
    return parser.parse_args(argv)


def run_once(args: argparse.Namespace, settings: Settings) -> int:
    """Run the report once (this is what the scheduler calls every morning)."""
    now = datetime.now(timezone.utc)
    STATS["last_run"] = now.timestamp()
    STATS["last_ok"] = False
    stage = "startup"

    try:
        if args.test_email:
            stage = "test-email"
            deliver.send_email(
                settings,
                "market-report: test email",
                f"Test email sent at {now:%Y-%m-%d %H:%M} UTC.",
            )
            STATS["last_ok"] = True
            return 0

        stage = "market-data"
        snapshot = market.fetch_snapshot()
        log.info(
            "market data %s: S&P %.2f (%+.2f%%), VIX %.2f (%+.2f%%), vol %.2f%% (p%.0f)",
            snapshot.data_date,
            snapshot.sp500_close,
            snapshot.sp500_change_pct,
            snapshot.vix_close,
            snapshot.vix_change_pct,
            snapshot.vol_20d_pct,
            snapshot.vol_percentile,
        )

        if not args.force:
            stage = "calendar-check"
            send, reason = calendar_us.should_send_report(now, snapshot.data_date)
            log.info("calendar check: %s", reason)
            if not send:
                log.info("nothing to send today")
                STATS["last_ok"] = True
                return 0

            if state.already_sent(snapshot.data_date.isoformat()):
                log.info("report for %s was already sent; skipping", snapshot.data_date)
                STATS["last_ok"] = True
                return 0

        stage = "news"
        items = news.collect_news(settings.finnhub_api_key, now)
        log.info("collected %d news items from the last 24h", len(items))

        stage = "analysis"
        analysis = analyze.analyze(snapshot, items, settings)
        log.info(
            "analysis: %d causes, no_clear_cause=%s",
            len(analysis.causes),
            analysis.no_clear_cause,
        )

        stage = "render"
        subject, body = report.render(snapshot, analysis, now)

        if args.dry_run:
            print(subject)
            print()
            print(body)
            log.info("dry run: report printed, nothing sent")
            STATS["last_ok"] = True
            return 0

        stage = "email"
        deliver.send_email(settings, subject, body)

        stage = "state"
        state.mark_sent(snapshot.data_date.isoformat(), now)
        STATS["last_success"] = now.timestamp()
        STATS["last_ok"] = True
        log.info("done: report for %s sent", snapshot.data_date)
        return 0

    except Exception as exc:  # noqa: BLE001 - top-level guard
        log.exception("run failed at stage %s", stage)
        if not args.dry_run and not args.test_email:
            deliver.send_error(settings, stage, exc)
        return 1


def run(args: argparse.Namespace) -> int:
    settings = load_settings()
    setup_logging(settings.log_level)

    metrics_server.start_metrics_server(
        int(os.getenv("METRICS_PORT", "9101")),
        lambda: STATS,
    )

    if args.schedule:
        from .scheduler import run_forever

        run_forever(
            lambda: run_once(args, settings),
            on_next=lambda target: STATS.update(next_run=target.timestamp()),
        )
        return 0

    return run_once(args, settings)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        return run(args)
    except ConfigError as exc:
        print(f"config error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
