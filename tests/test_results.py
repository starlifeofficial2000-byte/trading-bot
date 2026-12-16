import pandas as pd

from app import results

T0 = 1_765_800_000 - 1_765_800_000 % 900   # a 15m candle boundary


def sig(status="BUY", entry=1.2700, sl=1.2690, tp=1.2720, risk=20.0):
    return dict(status=status, signal="Bullish pin bar", signal_tf="15m", entry=entry, stop_loss=sl,
                take_profit=tp, stop_pips=10, reward_risk=2.0, zone=["At support"],
                position={"ok": True, "lots": 0.2, "risk_usd": risk})


def candles(rows, start=T0):
    return pd.DataFrame([dict(time=pd.Timestamp(start + 900 * i, unit="s", tz="UTC"), open=o, high=h, low=l, close=c)
                         for i, (o, h, l, c) in enumerate(rows)])


def test_buy_hits_take_profit():
    results.add(sig(), "k1", now=T0 + 45)
    assert results.update(candles([(1.2700, 1.2710, 1.2695, 1.2705)])) == []        # nothing hit yet
    done = results.update(candles([(1.2700, 1.2710, 1.2695, 1.2705), (1.2705, 1.2722, 1.2700, 1.2720)]))
    assert [d["state"] for d in done] == ["won"] and done[0]["R"] == 2.0 and done[0]["pnl_usd"] == 40.0
    s = results.summary()
    assert s["wins"] == 1 and s["total_R"] == 2.0 and s["open"] == 0


def test_candles_before_the_signal_are_ignored():
    results.add(sig(), "k1", now=T0 + 900 + 45)
    # the first candle (before the signal) went below the stop: must not count
    done = results.update(candles([(1.2700, 1.2701, 1.2680, 1.2700), (1.2700, 1.2705, 1.2695, 1.2700)]))
    assert done == [] and results.load()[0]["state"] == "open"


def test_stop_and_target_in_one_candle_counts_as_loss():
    results.add(sig("SELL", 1.2700, 1.2710, 1.2680), "k2", now=T0)
    done = results.update(candles([(1.2700, 1.2712, 1.2678, 1.2700)]))
    assert done[0]["state"] == "lost" and done[0]["R"] == -1.0 and done[0]["pnl_usd"] == -20.0


def test_pending_order_not_reached_is_cancelled():
    results.add(sig("BUY STOP", 1.2750, 1.2700, 1.2850), "k3", now=T0)
    flat = [(1.2700, 1.2710, 1.2695, 1.2705)] * results.PENDING_CANDLES
    done = results.update(candles(flat))
    assert done[0]["state"] == "not triggered" and results.summary()["closed"] == 0


def test_same_signal_tracked_once():
    results.add(sig(), "k1", now=T0)
    results.add(sig(), "k1", now=T0 + 900)
    assert len(results.load()) == 1
