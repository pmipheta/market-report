import numpy as np
import pandas as pd
import pytest

from app.market import compute_volatility, snapshot_from_frames


def _frame(closes: list[float]) -> pd.DataFrame:
    index = pd.date_range("2026-01-01", periods=len(closes), freq="B")
    return pd.DataFrame({"Close": closes}, index=index)


def test_volatility_is_zero_for_constant_returns():
    # 1% growth every day -> constant log return -> zero standard deviation
    closes = [100 * (1.01 ** i) for i in range(60)]
    vol, percentile = compute_volatility(pd.Series(closes))

    assert vol == pytest.approx(0.0, abs=1e-6)
    assert 0.0 <= percentile <= 100.0


def test_volatility_percentile_is_high_for_latest_spike():
    rng = np.random.default_rng(7)
    calm = 100 * np.exp(np.cumsum(rng.normal(0, 0.002, 300)))
    # last 25 days: much larger moves
    spike = calm[-1] * np.exp(np.cumsum(rng.normal(0, 0.03, 25)))
    closes = np.concatenate([calm, spike])

    vol, percentile = compute_volatility(pd.Series(closes))

    assert vol > 10.0
    assert percentile > 90.0


def test_snapshot_computes_change_and_volatility():
    sp = _frame([100.0, 101.0, 102.0, 103.0] + [103.0 + 0.5 * i for i in range(40)])
    vix = _frame([20.0] + [20.0 + 0.1 * i for i in range(43)])

    snapshot = snapshot_from_frames(sp, vix)

    assert snapshot.data_date.isoformat() == sp.index[-1].date().isoformat()
    assert snapshot.sp500_close == pytest.approx(sp["Close"].iloc[-1])
    assert snapshot.sp500_change_pct == pytest.approx(
        (sp["Close"].iloc[-1] - sp["Close"].iloc[-2]) / sp["Close"].iloc[-2] * 100, rel=1e-3
    )
    assert snapshot.vix_close == pytest.approx(vix["Close"].iloc[-1])
    assert 0.0 <= snapshot.vol_percentile <= 100.0


def test_snapshot_rejects_empty_frame():
    with pytest.raises(ValueError):
        snapshot_from_frames(pd.DataFrame(), pd.DataFrame({"Close": [1.0]}))


def test_snapshot_negative_change_is_reported():
    sp = _frame([100.0 - i for i in range(30)])
    vix = _frame([20.0 + 0.1 * i for i in range(30)])

    snapshot = snapshot_from_frames(sp, vix)

    assert snapshot.sp500_change_pct < 0
    assert snapshot.sp500_change_pct == pytest.approx(-1.0 / 72.0 * 100, rel=1e-3)


def test_snapshot_requires_at_least_two_prices():
    sp = _frame([100.0])
    vix = _frame([20.0, 21.0])

    with pytest.raises(ValueError):
        snapshot_from_frames(sp, vix)


def test_volatility_requires_enough_history():
    with pytest.raises(ValueError):
        compute_volatility(pd.Series([100.0, 101.0]))


def test_volatility_percentile_is_bounded():
    rng = np.random.default_rng(3)
    closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.01, 400)))

    vol, percentile = compute_volatility(pd.Series(closes))

    assert vol > 0
    assert 0.0 <= percentile <= 100.0
