"""Tiny Prometheus metrics endpoint for the scheduler container."""

from __future__ import annotations

import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

log = logging.getLogger(__name__)


class _MetricsHandler(BaseHTTPRequestHandler):
    server_version = "market-report-metrics/1.0"

    def do_GET(self) -> None:  # noqa: N802 - http.server API
        if self.path != "/metrics":
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return

        body = self.server.render_metrics()  # type: ignore[attr-defined]
        payload = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args) -> None:  # keep the container log clean
        return


def _number(value: float | int | None) -> str:
    return "0" if not value else str(int(value))


def render_metrics(stats: dict) -> str:
    return "\n".join(
        [
            "# HELP market_report_up Process is running",
            "# TYPE market_report_up gauge",
            "market_report_up 1",
            "# HELP market_report_last_run_timestamp_seconds Unix time of the last run attempt",
            "# TYPE market_report_last_run_timestamp_seconds gauge",
            f"market_report_last_run_timestamp_seconds {_number(stats.get('last_run'))}",
            "# HELP market_report_last_success_timestamp_seconds Unix time of the last successful run",
            "# TYPE market_report_last_success_timestamp_seconds gauge",
            f"market_report_last_success_timestamp_seconds {_number(stats.get('last_success'))}",
            "# HELP market_report_last_run_ok 1 when the last run completed without error",
            "# TYPE market_report_last_run_ok gauge",
            f"market_report_last_run_ok {1 if stats.get('last_ok') else 0}",
            "# HELP market_report_next_run_timestamp_seconds Unix time of the next scheduled run",
            "# TYPE market_report_next_run_timestamp_seconds gauge",
            f"market_report_next_run_timestamp_seconds {_number(stats.get('next_run'))}",
            "",
        ]
    )


def start_metrics_server(port: int, stats_provider: Callable[[], dict]) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("0.0.0.0", port), _MetricsHandler)
    server.render_metrics = lambda: render_metrics(stats_provider())  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True, name="metrics")
    thread.start()
    log.info("metrics server listening on :%d", port)
    return server
