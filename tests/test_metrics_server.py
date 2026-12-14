import urllib.error
import urllib.request

from app.metrics_server import render_metrics, start_metrics_server


def test_render_metrics_contains_gauges():
    body = render_metrics(
        {"last_run": 100, "last_success": 90, "last_ok": True, "next_run": 200}
    )

    assert "market_report_up 1" in body
    assert "market_report_last_run_timestamp_seconds 100" in body
    assert "market_report_last_success_timestamp_seconds 90" in body
    assert "market_report_last_run_ok 1" in body
    assert "market_report_next_run_timestamp_seconds 200" in body


def test_render_metrics_handles_empty_stats():
    body = render_metrics({})

    assert "market_report_last_run_timestamp_seconds 0" in body
    assert "market_report_last_run_ok 0" in body


def test_metrics_server_serves_prometheus_text():
    stats = {"last_run": 5, "last_ok": True}
    server = start_metrics_server(0, lambda: stats)

    try:
        port = server.server_address[1]
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as response:
            body = response.read().decode("utf-8")
            assert response.status == 200
            assert "text/plain" in response.headers.get("Content-Type", "")

        assert "market_report_last_run_timestamp_seconds 5" in body

        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/nope", timeout=5)
            raise AssertionError("expected 404")
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
    finally:
        server.shutdown()
        server.server_close()
