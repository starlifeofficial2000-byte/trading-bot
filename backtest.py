"""Replay the rule engine over history to see how its suggestions would have done.

Usage:
  python backtest.py GBPUSD_M15.csv [--balance 100] [--risk 1]

Input: 15-minute candles with columns time, open, high, low, close
(export from MetaTrader 5: View > Symbols > Bars > GBPUSD M15 > Export).
The script builds the 4H, daily and weekly candles itself. News filtering is not simulated.
Trades that need less than 0.01 lot are still counted at the 1% risk, so the result
shows the strategy's edge; your real $100 account may have to skip some of them.
"""
import argparse

import pandas as pd

from app import engine


def resample(df, rule):
    return (df.set_index("time").resample(rule, label="left", closed="left")
            .agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
            .dropna().reset_index())


def load(path):
    df = pd.read_csv(path, sep=None, engine="python")
    df.columns = [c.strip("<>").lower() for c in df.columns]
    if "time" not in df.columns and "date" in df.columns:  # MT5 export has separate DATE and TIME columns
        df["time"] = df["date"]
    elif "date" in df.columns:
        df["time"] = df["date"].astype(str) + " " + df["time"].astype(str)
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df[["time", "open", "high", "low", "close"]].sort_values("time").reset_index(drop=True)


def run(m15, balance=100.0, risk=1.0, step=1):
    h4_all, d1_all, w1_all = resample(m15, "4h"), resample(m15, "1D"), resample(m15, "W-MON")
    trades, pos, start = [], None, balance
    for i in range(200, len(m15), step):
        bar = m15.iloc[i]
        if pos:
            d = 1 if pos["dir"] == "BUY" else -1
            if pos.get("pending"):
                if (d == 1 and bar["high"] >= pos["entry"]) or (d == -1 and bar["low"] <= pos["entry"]):
                    pos["pending"] = False
                elif i - pos["i"] > 16:   # pending order not triggered within 4 hours: cancel
                    pos = None
                continue
            hit_sl = bar["low"] <= pos["sl"] if d == 1 else bar["high"] >= pos["sl"]
            hit_tp = bar["high"] >= pos["tp"] if d == 1 else bar["low"] <= pos["tp"]
            if hit_sl or hit_tp:
                r = -1.0 if hit_sl else pos["rr"]           # stop counted first if both hit
                pnl = balance * risk / 100 * r
                balance += pnl
                trades.append(dict(open_time=pos["time"], close_time=bar["time"], side=pos["dir"], signal=pos["signal"],
                                   entry=pos["entry"], sl=pos["sl"], tp=pos["tp"], R=r, pnl=round(pnl, 2), balance=round(balance, 2)))
                pos = None
            continue
        t = bar["time"]
        # only candles that had CLOSED at time t are visible (no look-ahead)
        h4 = h4_all[h4_all["time"] + pd.Timedelta(hours=4) <= t + pd.Timedelta(minutes=15)]
        d1 = d1_all[d1_all["time"] + pd.Timedelta(days=1) <= t]
        w1 = w1_all[w1_all["time"] + pd.Timedelta(days=7) <= t]
        if len(h4) < 60 or len(d1) < 30:
            continue
        a = engine.analyse(w1.tail(150), d1.tail(300), h4.tail(400), m15.iloc[max(0, i - 199):i + 1], balance, risk)
        if a.status != "WAIT" and a.take_profit and a.reward_risk:
            pos = dict(dir=a.status.split()[0], entry=a.entry, sl=a.stop_loss, tp=a.take_profit, rr=a.reward_risk,
                       signal=a.signal, time=t, i=i, pending="STOP" in a.status)
    tr = pd.DataFrame(trades)
    return tr, start, balance


def report(tr, start, end):
    if tr.empty:
        print("No trades in this period.")
        return
    wins = (tr["R"] > 0).mean()
    eq = pd.concat([pd.Series([start]), tr["balance"]])
    dd = ((eq - eq.cummax()) / eq.cummax()).min()
    print(f"Trades: {len(tr)} | Win rate: {wins:.0%} | Average R: {tr['R'].mean():.2f} | Total R: {tr['R'].sum():.1f}")
    print(f"Balance: ${start:.2f} -> ${end:.2f} ({end / start - 1:+.1%}) | Worst drawdown: {dd:.1%}")
    print(tr.groupby("signal")["R"].agg(["count", "mean", "sum"]).round(2).to_string())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--balance", type=float, default=100)
    ap.add_argument("--risk", type=float, default=1)
    args = ap.parse_args()
    tr, s, e = run(load(args.csv), args.balance, args.risk)
    report(tr, s, e)
    tr.to_csv("trades.csv", index=False)
    print("All trades saved to trades.csv")
