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


def test_lot_size_caps_risk_at_40_dollars():
    ok = engine.lot_size(40, 15)          # $40 / (15 pips * $10) = 0.2667 -> 0.26 lot
    assert ok["ok"] and ok["lots"] == 0.26 and ok["risk_usd"] == 39.0
    exact = engine.lot_size(40, 20)       # exactly $40: 0.20 lot, not rounded down to 0.19
    assert exact["lots"] == 0.2 and exact["risk_usd"] == 40.0
    too_wide = engine.lot_size(40, 450)   # even 0.01 lot would lose $45
    assert not too_wide["ok"] and "$45.00" in too_wide["note"]


def test_risk_budget_tracks_the_day():
    fresh = engine.risk_budget(40, 100, 0)
    assert fresh["left_today"] == 100 and not fresh["over_daily"]
    late = engine.risk_budget(40, 100, 78)
    assert late["left_today"] == 22 and not late["over_daily"]
    done = engine.risk_budget(40, 100, 100)
    assert done["left_today"] == 0 and done["over_daily"]


def test_full_analysis_runs_on_random_data():
    rng = np.random.default_rng(0)
    c = 1.27 * np.exp(np.cumsum(rng.normal(0, 0.002, 400)))
    o = np.r_[c[0], c[:-1]]
    df = pd.DataFrame(dict(time=pd.date_range("2025-01-01", periods=400, freq="4h"), open=o,
                           high=np.maximum(o, c) + 0.0008, low=np.minimum(o, c) - 0.0008, close=c))
    a = engine.analyse(df, df, df, df.tail(200))
    assert a.status in ("BUY", "SELL", "BUY STOP", "SELL STOP", "WAIT")
    assert len(a.checklist) >= 4


def _signal_data():
    rng = np.random.default_rng(253)      # this random walk ends in a SELL signal
    c = 1.27 * np.exp(np.cumsum(rng.normal(0, 0.002, 400)))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame(dict(time=pd.date_range("2025-01-01", periods=400, freq="4h"), open=o,
                             high=np.maximum(o, c) + 0.0008, low=np.minimum(o, c) - 0.0008, close=c))


def test_signal_risks_at_most_40_dollars():
    df = _signal_data()
    a = engine.analyse(df, df, df, df.tail(200))
    assert a.status == "SELL" and a.entry < a.stop_loss and a.take_profit < a.entry
    assert a.position["ok"] and a.position["risk_usd"] <= 40
    # the lot size really loses that much at the stop: lots x stop pips x $10 per pip
    assert abs(a.position["lots"] * a.stop_pips * 10 - a.position["risk_usd"]) < 0.01


def test_signals_still_shown_after_daily_limit_with_warning():
    df = _signal_data()
    before = engine.analyse(df, df, df, df.tail(200), risk_used_today=80)
    assert before.status == "SELL" and before.risk_warning is None
    after = engine.analyse(df, df, df, df.tail(200), risk_used_today=120)
    assert after.status == "SELL"                                    # still shown...
    assert after.position["risk_usd"] <= 40                          # ...still at most $40
    assert "daily limit" in after.risk_warning
    assert all(c["ok"] for c in after.checklist)                     # ...and only when every book rule passed


def test_signal_blocked_outside_london_new_york():
    df = _signal_data()
    a = engine.analyse(df, df, df, df.tail(200), session_block="Outside London / New York hours")
    assert a.status == "WAIT" and a.trade_status == "SELL"
    assert "outside London / New York hours" in a.headline
    ok = engine.analyse(df, df, df, df.tail(200), session="London session open")
    assert ok.status == "SELL" and any(c["rule"].startswith("London or New York") and c["ok"] for c in ok.checklist)


def test_4h_signal_only_right_after_the_4h_close():
    h4 = pd.DataFrame(dict(time=pd.date_range("2025-01-01", periods=10, freq="4h"), open=1.0, high=1.0, low=1.0, close=1.0))
    end = h4["time"].iloc[-1] + pd.Timedelta(hours=4)          # last 4H candle closed here
    m15_at = lambda close: pd.DataFrame(dict(time=pd.date_range(end=close - pd.Timedelta(minutes=15), periods=5, freq="15min")))
    assert engine.fresh_4h(h4, m15_at(end))                      # first check after the 4H close
    assert not engine.fresh_4h(h4, m15_at(end + pd.Timedelta(minutes=15)))   # 15 minutes later: entry has passed


def test_signal_dropped_when_price_already_passed_its_stop(monkeypatch):
    df = _signal_data()
    price = float(df["close"].iloc[-1])
    # a bearish signal whose high (the stop side) is already below the current price
    monkeypatch.setattr(engine, "candle_pattern",
                        lambda f: dict(name="Bearish pin bar", direction=-1, high=price - 0.0030, low=price - 0.0050))
    a = engine.analyse(df, df, df, df.tail(200))
    assert a.status == "WAIT" and "already went past" in a.headline


def test_stop_leaves_atr_room_beyond_the_tail():
    df = _signal_data()
    tight = engine.analyse(df, df, df, df.tail(200), stop_atr=0)
    room = engine.analyse(df, df, df, df.tail(200), stop_atr=0.5)
    atr15 = float(engine.atr(df.tail(200)).iloc[-1])
    assert tight.status == "SELL"
    assert abs((room.stop_loss - tight.stop_loss) - 0.5 * atr15) < 1e-4   # SELL: the stop moves up


def test_daily_trend_filter_needs_the_daily_chart_trending_the_same_way(monkeypatch):
    df = _signal_data()                       # 4H/15m give a SELL
    d1 = df.copy()
    real = engine.market_structure
    monkeypatch.setattr(engine, "market_structure", lambda x, k=3: "range" if x is d1 else real(x, k))
    blocked = engine.analyse(df, d1, df, df.tail(200), daily_trend=True)   # daily is ranging, not falling
    assert blocked.status == "WAIT" and not blocked.daily_ok
    assert any(c["rule"].startswith("Daily") and not c["ok"] for c in blocked.checklist)
    assert engine.analyse(df, d1, df, df.tail(200), daily_trend=False).status == "SELL"


def _h1(rows):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"]).assign(
        time=pd.date_range("2025-01-01", periods=len(rows), freq="1h"))


def test_demand_zone_found_when_price_returns_to_the_base():
    flat = [(1.2500, 1.2505, 1.2495, 1.2500)] * 20
    base = [(1.2500, 1.2506, 1.2494, 1.2501)]                        # small body: the base
    rally = [(1.2501, 1.2540, 1.2500, 1.2538), (1.2538, 1.2560, 1.2535, 1.2558)]   # strong move up
    away = [(1.2558, 1.2565, 1.2550, 1.2560)] * 10
    back = [(1.2560, 1.2562, 1.2510, 1.2512), (1.2512, 1.2515, 1.2503, 1.2510)]    # now back at the zone
    h1 = _h1(flat + base + rally + away + back)
    z = engine.supply_demand_zone(h1, 1, 1.2503, 1.2515)
    assert z and abs(z["low"] - 1.2494) < 1e-6 and abs(z["high"] - 1.2506) < 1e-6
    assert engine.supply_demand_zone(h1, -1, 1.2503, 1.2515) is None   # no supply zone there
    assert engine.supply_demand_zone(h1, 1, 1.2550, 1.2560) is None    # price is not at the zone


def test_zone_setup_gives_a_signal_without_a_candle(monkeypatch):
    df = _signal_data()
    book = engine.analyse(df, df, df, df.tail(200), supply_demand=True)
    assert book.status == "SELL" and book.signal != "Supply/demand zone"   # the book still works alone
    monkeypatch.setattr(engine, "candle_pattern", lambda frame: None)    # no candle signal at all
    assert engine.analyse(df, df, df, df.tail(200), supply_demand=False).status == "WAIT"
    zone = {"low": book.price - 0.0005, "high": book.price + 0.0008, "time": "x"}
    monkeypatch.setattr(engine, "supply_demand_zone", lambda *a, **k: zone)
    a = engine.analyse(df, df, df, df.tail(200), supply_demand=True)
    assert a.signal == "Supply/demand zone" and a.status == "SELL"
    assert abs(a.stop_loss - (zone["high"] + engine.C.SPREAD_PIPS * engine.C.PIP)) < 1e-5
