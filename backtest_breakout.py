"""Replay the London breakout (app/breakout.py) over history.

Usage:
  python backtest_breakout.py GBPUSD_M15.csv [--cost 1.0] [--utc]

Same input as backtest.py (MT5 M15 export; server time converted to UTC unless --utc).
One breakout trade at a time. Entry at the signal candle's close, exits checked on the next
candles: stop first if a candle touches both, otherwise closed at the 20:00 UTC candle's open.
--cost = spread + slippage in pips charged on every trade.
"""
import argparse

import numpy as np
import pandas as pd

from app import breakout, config as C
from backtest import load, resample


def run(m15, cost_pips=1.0):
    d1_all, h1_all = resample(m15, "1D"), resample(m15, "1h")
    d1_end = (d1_all["time"] + pd.Timedelta(days=1)).to_numpy()
    h1_end = (h1_all["time"] + pd.Timedelta(hours=1)).to_numpy()
    T = m15["time"]
    O, H, L = (m15[c].to_numpy() for c in ("open", "high", "low"))
    hours, wd = T.dt.hour.to_numpy(), T.dt.day_of_week.to_numpy()
    t_end = (T + pd.Timedelta(minutes=15)).to_numpy()
    tsec = (T.astype("int64") // 10**9).to_numpy()
    trades, free_from = [], 0
    for i in range(200, len(m15) - 1):
        if i < free_from or wd[i] >= 5 or not (C.BREAKOUT_START_UTC <= hours[i] < C.BREAKOUT_END_UTC):
            continue
        nd = np.searchsorted(d1_end, t_end[i], side="right")
        nh = np.searchsorted(h1_end, t_end[i], side="right")
        if nd < 21 or nh < 15:
            continue
        a = breakout.analyse(d1_all.iloc[max(0, nd - 60):nd], h1_all.iloc[max(0, nh - 200):nh],
                             m15.iloc[i - C.BREAKOUT_CANDLES - 5:i + 1])
        if a.status == "WAIT":
            continue
        d = 1 if a.status == "BUY" else -1
        e, sl, tp, risk = a.entry, a.stop_loss, a.take_profit, abs(a.entry - a.stop_loss)
        R, j = None, i + 1
        while j < len(m15):
            if tsec[j] >= a.close_at:
                R = (O[j] - e) * d / risk
                break
            if (d == 1 and L[j] <= sl) or (d == -1 and H[j] >= sl):
                R = -1.0
                break
            if (d == 1 and H[j] >= tp) or (d == -1 and L[j] <= tp):
                R = abs(tp - e) / risk
                break
            j += 1
        if R is None:
            break
        trades.append(dict(time=T.iloc[i], side=a.status, stop_pips=a.stop_pips, R=R,
                           net=R - cost_pips / a.stop_pips))
        free_from = j + 1
    return pd.DataFrame(trades)


def report(t):
    if t.empty:
        print("No trades")
        return
    weeks = max((t.time.max() - t.time.min()).days / 7, 1)
    eq = t.net.cumsum()
    print(f"Trades {len(t)} ({len(t) / weeks:.1f} a week), win rate {(t.R > 0).mean():.0%}, "
          f"median stop {t.stop_pips.median():.1f} pips")
    print(f"Net {t.net.sum():+.1f}R (avg {t.net.mean():+.3f}R), worst drop {(eq - eq.cummax()).min():.1f}R")
    for y, g in t.groupby(t.time.dt.year):
        print(f"  {y}: {len(g)} trades, {g.net.sum():+.1f}R")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--cost", type=float, default=1.0)
    ap.add_argument("--utc", action="store_true")
    args = ap.parse_args()
    report(run(load(args.csv, server_time=not args.utc), args.cost))
