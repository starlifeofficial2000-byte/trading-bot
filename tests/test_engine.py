import numpy as np
import pandas as pd

from app import engine


def frame(rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"]).assign(
        time=pd.date_range("2025-01-01", periods=len(rows), freq="4h"))


def test_bullish_pin_bar():
    df = frame([(1.25, 1.252, 1.248, 1.251), (1.251, 1.253, 1.249, 1.250), (1.2500, 1.2506, 1.2440, 1.2504)])
    p = engine.candle_pattern(df)
    assert p["name"] == "Bullish pin bar" and p["direction"] == 1


def test_bearish_engulfing():
    df = frame([(1.25, 1.252, 1.248, 1.249), (1.2500, 1.2530, 1.2495, 1.2520), (1.2525, 1.2530, 1.2480, 1.2490)])
    p = engine.candle_pattern(df)
    assert p["name"] == "Bearish engulfing bar" and p["direction"] == -1


def test_inside_bar_false_breakout_bullish():
    mother = (1.2500, 1.2600, 1.2400, 1.2450)
    inside = (1.2450, 1.2550, 1.2420, 1.2500)
    fake = (1.2500, 1.2520, 1.2380, 1.2510)   # dips below mother low, closes back inside
    p = engine.candle_pattern(frame([mother, inside, fake]))
    assert p["name"].startswith("Inside bar false breakout (bullish)")


def test_structure_uptrend():
    x = np.arange(120)
    close = 1.20 + 0.0004 * x + 0.004 * np.sin(x / 3)
    df = pd.DataFrame(dict(open=close, high=close + 0.001, low=close - 0.001, close=close))
    assert engine.market_structure(df) == "up"


def test_lot_size_respects_1_percent():
    ok = engine.lot_size(100, 1, 8)      # $1 / (8 pips * $10) = 0.0125 -> 0.01 lot
    assert ok["ok"] and ok["lots"] == 0.01 and ok["risk_usd"] <= 1
    too_wide = engine.lot_size(100, 1, 25)
    assert not too_wide["ok"] and "2.5%" in too_wide["note"]


def test_full_analysis_runs_on_random_data():
    rng = np.random.default_rng(0)
    c = 1.27 * np.exp(np.cumsum(rng.normal(0, 0.002, 400)))
    o = np.r_[c[0], c[:-1]]
    df = pd.DataFrame(dict(time=pd.date_range("2025-01-01", periods=400, freq="4h"), open=o,
                           high=np.maximum(o, c) + 0.0008, low=np.minimum(o, c) - 0.0008, close=c))
    a = engine.analyse(df, df, df, df.tail(200))
    assert a.status in ("BUY", "SELL", "BUY STOP", "SELL STOP", "WAIT")
    assert len(a.checklist) >= 4
