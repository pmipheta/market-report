"""Market data: S&P 500 and VIX from yfinance, with volatility metrics."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import date
from typing import Callable

import numpy as np
import pandas as pd
import yfinance as yf

log = logging.getLogger(__name__)

TRADING_DAYS_PER_YEAR = 252
VOL_WINDOW = 20
PERCENTILE_LOOKBACK = 252  # ~1 trading year


@dataclass(frozen=True)
class MarketSnapshot:
    data_date: date
    sp500_close: float
    sp500_change_pct: float
    vix_close: float
    vix_change_pct: float
    vol_20d_pct: float
    vol_percentile: float


@dataclass(frozen=True)
class PricePoint:
    close: float
    change_pct: float


def _change_pct(closes: pd.Series, label: str) -> PricePoint:
    if len(closes) < 2:
        raise ValueError(f"{label}: need at least 2 closing prices")
    prev = float(closes.iloc[-2])
    last = float(closes.iloc[-1])
    if prev == 0:
        raise ValueError(f"{label}: previous close is zero")
    return PricePoint(close=last, change_pct=(last - prev) / prev * 100.0)


def compute_volatility(
    closes: pd.Series,
    window: int = VOL_WINDOW,
    lookback: int = PERCENTILE_LOOKBACK,
) -> tuple[float, float]:
    """Return (annualized 20-day volatility %, percentile over last ~1 year).

    Volatility uses the sample standard deviation of daily log returns,
    annualized by sqrt(252). Percentile is the share of the last `lookback`
    rolling-vol values that are <= today's value.
    """
    series = closes.astype(float).dropna()
    if len(series) < window + 2:
        raise ValueError("not enough history to compute volatility")

    log_returns = np.log(series / series.shift(1)).dropna()
    rolling = log_returns.rolling(window).std(ddof=1) * math.sqrt(TRADING_DAYS_PER_YEAR) * 100.0
    rolling = rolling.dropna()
    if rolling.empty:
        raise ValueError("not enough history to compute rolling volatility")

    latest = float(rolling.iloc[-1])
    history = rolling.tail(lookback)
    percentile = float((history <= latest).mean() * 100.0)

    return round(latest, 2), round(percentile, 1)


def snapshot_from_frames(
    sp500_frame: pd.DataFrame,
    vix_frame: pd.DataFrame,
) -> MarketSnapshot:
    """Build a MarketSnapshot from two frames with a 'Close' column."""
    for name, frame in (("^GSPC", sp500_frame), ("^VIX", vix_frame)):
        if frame is None or frame.empty or "Close" not in frame.columns:
            raise ValueError(f"{name}: empty or malformed price history")

    sp = sp500_frame["Close"].dropna()
    vix = vix_frame["Close"].dropna()

    sp_point = _change_pct(sp, "^GSPC")
    vix_point = _change_pct(vix, "^VIX")
    vol_pct, percentile = compute_volatility(sp)

    return MarketSnapshot(
        data_date=sp.index[-1].date(),
        sp500_close=round(sp_point.close, 2),
        sp500_change_pct=round(sp_point.change_pct, 2),
        vix_close=round(vix_point.close, 2),
        vix_change_pct=round(vix_point.change_pct, 2),
        vol_20d_pct=vol_pct,
        vol_percentile=percentile,
    )


def _fetch_frame(symbol: str, period: str = "2y") -> pd.DataFrame:
    frame = yf.Ticker(symbol).history(period=period, interval="1d", auto_adjust=False)
    if frame is None or frame.empty:
        raise RuntimeError(f"yfinance returned no data for {symbol}")
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    return frame.dropna(subset=["Close"])


def fetch_snapshot(
    fetcher: Callable[[str], pd.DataFrame] = _fetch_frame,
) -> MarketSnapshot:
    sp500_frame = fetcher("^GSPC")
    vix_frame = fetcher("^VIX")
    return snapshot_from_frames(sp500_frame, vix_frame)
