"""Replay the rule engine over history to see how its suggestions would have done.

Usage:
  python backtest.py GBPUSD_M15.csv [--balance 100] [--risk-trade 40] [--risk-day 100] [--stop-atr 0.5]

Input: 15-minute candles with columns time, open, high, low, close
(export from MetaTrader 5: View > Symbols > Bars > GBPUSD M15 > Export).
The script builds the 4H, daily and weekly candles itself and applies TRADING_SESSIONS like the
live site. MT5 server time is converted to UTC (use --utc if the file is already UTC). News filtering is not simulated.
Each trade is sized like the live site: at most --risk-trade dollars lost at the stop (skipped when
even 0.01 lot would lose more). Like the live site, trades after the day's --risk-day dollars are
used up are still taken; the report counts how many.
"""
import argparse

import pandas as pd

from app import engine, sessions


def resample(df, rule):
    return (df.set_index("time").resample(rule, label="left", closed="left")
            .agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
            .dropna().reset_index())


def load(path, server_time=True):
    """MT5 exports use the broker's server time. Most brokers (MetaQuotes included) run New York time
    + 7 hours, so each week opens at 00:00 Monday; server_time=True converts that to UTC."""
    df = pd.read_csv(path, sep=None, engine="python")
    df.columns = [c.strip("<>").lower() for c in df.columns]
    if "time" not in df.columns and "date" in df.columns:  # MT5 export has separate DATE and TIME columns
        df["time"] = df["date"]
    elif "date" in df.columns:
        df["time"] = df["date"].astype(str) + " " + df["time"].astype(str)
    t = pd.to_datetime(df["time"])
    if server_time and t.dt.tz is None:
        t = (t - pd.Timedelta(hours=7)).dt.tz_localize("America/New_York", ambiguous="NaT", nonexistent="NaT")
    df["time"] = pd.to_datetime(t, utc=True)
    df = df.dropna(subset=["time"])
    return df[["time", "open", "high", "low", "close"]].sort_values("time").reset_index(drop=True)


def run(m15, balance=100.0, risk_trade=40.0, risk_day=100.0, step=1, stop_atr=None):
    h4_all, d1_all, w1_all = resample(m15, "4h"), resample(m15, "1D"), resample(m15, "W-MON")
    h1_all = resample(m15, "1h")
    trades, pos, start = [], None, balance
    day_risk = {}   # date -> dollars risked by trades opened that day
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
                pnl = pos["risk_usd"] * r
                balance += pnl
                trades.append(dict(open_time=pos["time"], close_time=bar["time"], side=pos["dir"], signal=pos["signal"],
                                   entry=pos["entry"], sl=pos["sl"], tp=pos["tp"], lots=pos["lots"], over_daily=pos["over_daily"], R=r, pnl=round(pnl, 2), balance=round(balance, 2)))
                pos = None
            continue
        t = bar["time"]
        # only candles that had CLOSED at time t are visible (no look-ahead)
        h4 = h4_all[h4_all["time"] + pd.Timedelta(hours=4) <= t + pd.Timedelta(minutes=15)]
        d1 = d1_all[d1_all["time"] + pd.Timedelta(days=1) <= t]
        w1 = w1_all[w1_all["time"] + pd.Timedelta(days=7) <= t]
        if len(h4) < 60 or len(d1) < 30:
            continue
        day = t.date()
        # the live site checks right after each 15m close, with the same session filter
        now = (t + pd.Timedelta(minutes=15)).to_pydatetime()
        a = engine.analyse(w1.tail(150), d1.tail(300), h4.tail(400), m15.iloc[max(0, i - 199):i + 1],
                           session_block=sessions.block(now),
                           h1=h1_all[h1_all["time"] + pd.Timedelta(hours=1) <= t + pd.Timedelta(minutes=15)].tail(600),
                           risk_per_trade=risk_trade, daily_risk=risk_day, risk_used_today=day_risk.get(day, 0.0),
                           **({} if stop_atr is None else {"stop_atr": stop_atr}))
        if a.status != "WAIT" and a.take_profit and a.reward_risk:
            pos = dict(dir=a.status.split()[0], entry=a.entry, sl=a.stop_loss, tp=a.take_profit, rr=a.reward_risk,
                       signal=a.signal, time=t, i=i, pending="STOP" in a.status,
                       lots=a.position["lots"], risk_usd=a.position["risk_usd"], over_daily=a.risk["over_daily"])
            day_risk[day] = day_risk.get(day, 0.0) + a.position["risk_usd"]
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
    print(f"Trades taken after the day's risk limit was used: {int(tr['over_daily'].sum())}")
    print(tr.groupby("signal")["R"].agg(["count", "mean", "sum"]).round(2).to_string())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv")
    ap.add_argument("--balance", type=float, default=100)
    ap.add_argument("--risk-trade", type=float, default=40, help="most dollars one trade may lose")
    ap.add_argument("--risk-day", type=float, default=100, help="most dollars all of one day's trades may risk")
    ap.add_argument("--utc", action="store_true", help="times in the file are already UTC (not MT5 server time)")
    ap.add_argument("--stop-atr", type=float, default=None, help="stop room beyond the tail in 15m ATRs (default: STOP_ATR)")
    args = ap.parse_args()
    tr, s, e = run(load(args.csv, server_time=not args.utc), args.balance, args.risk_trade, args.risk_day, stop_atr=args.stop_atr)
    report(tr, s, e)
    tr.to_csv("trades.csv", index=False)
    print("All trades saved to trades.csv")
