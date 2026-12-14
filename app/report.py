"""Render the report text (Thai summary lines, English interpretation)."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from .analyze import Analysis
from .market import MarketSnapshot

ICT = ZoneInfo("Asia/Bangkok")


def _direction_th(pct: float) -> str:
    return "ขึ้น" if pct >= 0 else "ลง"


def render(
    snapshot: MarketSnapshot,
    analysis: Analysis,
    now: datetime,
) -> tuple[str, str]:
    sent_at = now.astimezone(ICT)
    subject = f"US Market Report — {sent_at.date().isoformat()}"

    lines: list[str] = [
        f"US Market Report — {sent_at:%Y-%m-%d %H:%M} ICT",
        f"ข้อมูลตลาด: {snapshot.data_date.isoformat()} (US close)",
        "",
        "FACTS",
        (
            f"S&P 500: {_direction_th(snapshot.sp500_change_pct)} "
            f"{abs(snapshot.sp500_change_pct):.2f}% (close {snapshot.sp500_close:,.2f})"
        ),
        (
            f"ความผันผวน 20 วัน: {snapshot.vol_20d_pct:.2f}% "
            f"(percentile {snapshot.vol_percentile:.0f})"
        ),
        f"VIX: {snapshot.vix_close:,.2f} ({snapshot.vix_change_pct:+.2f}%)",
        "",
        "INTERPRETATION — likely causes (English)",
    ]

    if analysis.no_clear_cause or not analysis.causes:
        lines.append("No clear cause identified from the last 24 hours of news.")
    else:
        for number, cause in enumerate(analysis.causes[:3], start=1):
            item = cause.item
            published = item.published_at.astimezone(ICT).strftime("%Y-%m-%d")
            lines.append(f"{number}. {cause.text}")
            lines.append(f"   Source: {item.source}, {published} — {item.title}")
            lines.append(f"   {item.url}")
            if number < len(analysis.causes):
                lines.append("")

    lines.extend(
        [
            "",
            "Facts come from market data (yfinance). Interpretations are the model's "
            "reading of the cited news and may be incomplete or wrong.",
            "",
            "Educational information only — not investment advice.",
        ]
    )

    return subject, "\n".join(lines)
