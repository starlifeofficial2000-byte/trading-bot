import pandas as pd

from app import breakout, config, notify, results

DAY0 = pd.Timestamp("2026-03-02", tz="UTC")   # a Monday


def frame(times, closes, spread=0.0005):
    return pd.DataFrame(dict(time=times, open=closes, high=[c + spread for c in closes],
                             low=[c - spread for c in closes], close=closes))


def setup(last_close, hour=8, daily_up=True):
    end = DAY0 + pd.Timedelta(hours=hour)                     # open time of the last closed 15m candle
    t15 = pd.date_range(end=end, periods=150, freq="15min")
    m15 = frame(t15, [1.2700] * 149 + [last_close])
    t1 = pd.date_range(end=end, periods=50, freq="1h")
    h1 = frame(t1, [1.2700] * 50, spread=0.0006)                  # 1H range 12 pips -> ATR ~12 pips
    d1_closes = [1.20 + 0.001 * i for i in range(40)] if daily_up else [1.30 - 0.001 * i for i in range(40)]
    d1 = frame(pd.date_range(end=DAY0 - pd.Timedelta(days=1), periods=40, freq="1D"), d1_closes)
    return d1, h1, m15


def test_buy_on_close_above_24h_high_in_london_morning():
    d1, h1, m15 = setup(1.2720)
    a = breakout.analyse(d1, h1, m15)
    assert a.status == "BUY" and a.signal == breakout.NAME
    assert a.stop_loss < a.entry < a.take_profit
    assert abs((a.take_profit - a.entry) - 4 * (a.entry - a.stop_loss)) < 2e-5
    assert a.close_at == int((DAY0 + pd.Timedelta(hours=20)).timestamp())
    assert a.position["ok"] and a.position["risk_usd"] <= config.RISK_PER_TRADE_USD


def test_no_trade_against_daily_trend_or_outside_hours_or_inside_range():
    d1, h1, m15 = setup(1.2720, daily_up=False)
    assert breakout.analyse(d1, h1, m15).status == "WAIT"
    d1, h1, m15 = setup(1.2720, hour=14)
    assert breakout.analyse(d1, h1, m15).status == "WAIT"
    d1, h1, m15 = setup(1.2702)
    assert breakout.analyse(d1, h1, m15).status == "WAIT"


def test_sell_and_one_trade_at_a_time():
    d1, h1, m15 = setup(1.2680, daily_up=False)
    assert breakout.analyse(d1, h1, m15).status == "SELL"
    assert breakout.analyse(d1, h1, m15, busy=True).status == "WAIT"


def test_alert_mentions_close_time_and_results_close_at_20_utc():
    d1, h1, m15 = setup(1.2720)
    a = breakout.analyse(d1, h1, m15).to_dict()
    key, msg, is_signal = notify.build_alert(a)
    assert is_signal and "Close by: 20:00 UTC" in msg
    now = int((DAY0 + pd.Timedelta(hours=8, minutes=15)).timestamp()) + 45
    results.add(a, key, now=now)
    assert results.open_signal(breakout.NAME)
    # price drifts up a little but hits neither stop nor target until 20:00
    t = pd.date_range(DAY0 + pd.Timedelta(hours=8, minutes=15), DAY0 + pd.Timedelta(hours=20), freq="15min")
    bars = frame(t, [a["entry"] + 0.0005] * len(t), spread=0.0001)
    done = results.update(bars)
    assert len(done) == 1 and done[0]["state"] == "closed" and 0 < done[0]["R"] < 1
    assert not results.open_signal(breakout.NAME)
    assert results.summary()["wins"] == 1
