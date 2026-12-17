"""London breakout: Claude's own setup, found from 4 years of GBP/USD data instead of from the book.

Rules (see README "London breakout"):
  1. Only during the London morning, 07:00-11:59 UTC (= Ghana time), Monday to Friday.
  2. A 15m candle CLOSES above the highest high of the previous 24 hours (96 candles) -> BUY,
     or below the lowest low -> SELL.
  3. The daily trend must agree: the last daily close is above its 20-day EMA for a BUY, below for a SELL.
  4. Enter now (at the next candle's open). Stop = 1 x the 1H ATR(14), target = 4 x the 1H ATR.
     If neither is hit, close the trade at 20:00 UTC the same day.

Tested on Daniel's MT5 export (Dec 2022 - Dec 2026), tuned on 2023-24 and checked on 2025-26:
315 trades (1.5 a week), 31% wins, +56R after 1 pip of costs per trade. Settings next to these
(64-128 candles, stop 1-1.25 ATR, target 3-5 ATR) also made money in both halves.
"""
from __future__ import annotations

import pandas as pd

from . import config as C
from .engine import Analysis, lot_size, risk_budget

NAME = "London breakout"


def wilder_atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift().fillna(df["close"])
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def _last_time(df: pd.DataFrame) -> pd.Timestamp:
    return pd.Timestamp(pd.to_datetime(df["time"], utc=True).iloc[-1])


def analyse(d1: pd.DataFrame, h1: pd.DataFrame | None, m15: pd.DataFrame, news_block: str | None = None,
            risk_per_trade: float = C.RISK_PER_TRADE_USD, daily_risk: float = C.DAILY_RISK_USD,
            risk_used_today: float = 0.0, busy: bool = False) -> Analysis:
    """d1, h1, m15 = CLOSED candles (time = candle open, UTC), oldest first.
    busy = a London breakout signal is still open (one breakout trade at a time, like the backtest)."""
    a = Analysis(news_block=news_block, signal=None)
    a.risk = risk_budget(risk_per_trade, daily_risk, risk_used_today)
    look = C.BREAKOUT_CANDLES
    a.price = float(m15["close"].iloc[-1])
    t = _last_time(m15)                       # open time of the last closed 15m candle
    hours_ok = t.weekday() < 5 and C.BREAKOUT_START_UTC <= t.hour < C.BREAKOUT_END_UTC
    a.session = "London morning" if hours_ok else ""
    a.checklist.append(dict(rule=f"London morning ({C.BREAKOUT_START_UTC:02d}:00-{C.BREAKOUT_END_UTC:02d}:00 UTC)",
                            ok=hours_ok, detail="Open" if hours_ok else "Outside the breakout hours"))

    enough = len(m15) > look and h1 is not None and len(h1) >= 15 and len(d1) >= 21
    hi = float(m15["high"].iloc[-look - 1:-1].max()) if len(m15) > look else None
    lo = float(m15["low"].iloc[-look - 1:-1].min()) if len(m15) > look else None
    want = 0
    if enough:
        want = 1 if a.price > hi else (-1 if a.price < lo else 0)
    a.side = {1: "BUY", -1: "SELL"}.get(want)
    a.checklist.append(dict(rule="15m candle closed past the last 24 hours' high or low", ok=want != 0,
                            detail=("Not enough candles yet" if not enough else
                                    f"Closed {a.price:.5f} above the 24h high {hi:.5f}" if want == 1 else
                                    f"Closed {a.price:.5f} below the 24h low {lo:.5f}" if want == -1 else
                                    f"Inside the 24h range {lo:.5f}-{hi:.5f}")))

    daily_ok = False
    if len(d1) >= 21:
        ema = float(d1["close"].ewm(span=20, adjust=False).mean().iloc[-1])
        dclose = float(d1["close"].iloc[-1])
        dtrend = 1 if dclose > ema else -1
        daily_ok = want != 0 and dtrend == want
        a.bias = f"Daily close {'above' if dtrend == 1 else 'below'} its 20 EMA: breakout {'buys' if dtrend == 1 else 'sells'} only"
        a.checklist.append(dict(rule="Daily trend agrees (close vs 20-day EMA)", ok=daily_ok,
                                detail=f"Daily close {dclose:.5f}, 20 EMA {ema:.5f}"))
    a.daily_ok = daily_ok
    a.checklist.append(dict(rule="No London breakout trade already open", ok=not busy,
                            detail="One is still open" if busy else "Clear"))
    a.checklist.append(dict(rule="No high-impact GBP/USD news close by", ok=not news_block, detail=news_block or "Clear"))

    if not (hours_ok and want and daily_ok and enough):
        a.status = "WAIT"
        bad = next((c for c in a.checklist if not c["ok"]), None)
        a.headline = "Breakout: waiting" + (f" ({bad['rule'].lower()})" if bad else "")
        a.side = None          # no heads-up alerts for the breakout: its signal comes all at once
        return a

    atr1 = float(wilder_atr(h1).iloc[-1])
    entry = a.price
    sl = entry - want * C.BREAKOUT_STOP_ATR * atr1
    tp = entry + want * C.BREAKOUT_TARGET_ATR * atr1
    close_at = t.normalize() + pd.Timedelta(hours=C.BREAKOUT_EXIT_UTC)
    a.entry, a.stop_loss, a.take_profit = round(entry, 5), round(sl, 5), round(tp, 5)
    a.stop_pips = round(abs(entry - sl) / C.PIP, 1)
    a.target_pips = round(abs(tp - entry) / C.PIP, 1)
    a.reward_risk = round(C.BREAKOUT_TARGET_ATR / C.BREAKOUT_STOP_ATR, 2)
    a.close_at = int(close_at.timestamp())
    a.signal, a.signal_tf = NAME, "15m"
    a.zone = [f"Broke the last 24 hours' {'high' if want == 1 else 'low'} ({hi if want == 1 else lo:.5f}) in the London morning",
              f"Daily trend agrees; stop 1 x 1H ATR, target {C.BREAKOUT_TARGET_ATR:g} x",
              f"Close by {C.BREAKOUT_EXIT_UTC:02d}:00 UTC if neither is hit"]
    r = a.risk
    a.position = lot_size(r["per_trade"], a.stop_pips, f" (${r['per_trade']:g} per trade)")
    a.checklist.append(dict(rule=f"Risk at most ${r['per_trade']:g} per trade", ok=a.position["ok"],
                            detail=a.position["note"] or f"{a.position['lots']} lots, risking ${a.position['risk_usd']:g}"))
    if r["over_daily"]:
        a.risk_warning = (f"Today's signals already risked ${r['used_today']:g}, your ${r['daily']:g} daily limit. "
                          "This one passed every breakout rule, but taking it is your choice.")
    a.trade_status = "BUY" if want == 1 else "SELL"
    if busy or news_block or not a.position["ok"]:
        a.side = None
    if busy:
        a.status, a.headline = "WAIT", "Breakout found but a London breakout trade is still open."
    elif news_block:
        a.status, a.headline = "WAIT", f"Breakout found but news is close: {news_block}"
    elif not a.position["ok"]:
        a.status, a.headline = "WAIT", "Breakout found but the stop is too wide for your $" + f"{r['per_trade']:g} limit. Skip it."
    else:
        a.status = a.trade_status
        a.headline = f"{a.status} setup: {NAME} on 15m"
    return a
