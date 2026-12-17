"""Results tracker: what each signal the bot sent actually did on the chart.

Every signal is saved to data/results.json when it is sent. After each 15m candle closes, open
signals are checked against the new candles:
  - pending  : a BUY STOP / SELL STOP order not reached yet (cancelled after 4 hours, like backtest.py)
  - open     : entry reached, waiting for the stop loss or take profit
  - won/lost : take profit or stop loss hit. If one candle touches both, it counts as a loss
               (we can't see which came first inside a 15m candle).
  - not triggered: the pending order was never reached.
  - closed   : a London breakout trade still open at its close time (20:00 UTC), closed at that price.
The bot cannot see your broker, so this is what the signal did, whether or not you took it.
"""
from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import pandas as pd

from . import config as C

log = logging.getLogger("signals.results")
RESULTS_FILE = Path(C.DATA_DIR) / "results.json"
PENDING_CANDLES = 16      # a pending order not reached within 4 hours is cancelled
MAX_ITEMS = 1000


def load() -> list[dict]:
    try:
        return json.loads(RESULTS_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return []


def _save(items: list[dict]):
    try:
        RESULTS_FILE.parent.mkdir(parents=True, exist_ok=True)
        RESULTS_FILE.write_text(json.dumps(items[-MAX_ITEMS:]))
    except OSError:
        log.warning("Could not save results", exc_info=True)


def add(a: dict, key: str, now: float | None = None):
    """Start tracking a signal that was just sent (a = Analysis.to_dict())."""
    if not (a.get("entry") and a.get("stop_loss") and a.get("take_profit")):
        return
    items = load()
    if any(i["key"] == key for i in items):
        return
    now = int(now or time.time())
    status = a.get("status") or ""
    p = a.get("position") or {}
    items.append(dict(
        key=key, time=now, side=status.split(" ")[0], order=status, signal=a.get("signal"),
        signal_tf=a.get("signal_tf"), entry=a["entry"], stop_loss=a["stop_loss"], take_profit=a["take_profit"],
        stop_pips=a.get("stop_pips"), reward_risk=a.get("reward_risk"), zone=a.get("zone") or [],
        lots=p.get("lots") if p.get("ok") else 0, risk_usd=p.get("risk_usd") if p.get("ok") else 0,
        # the signal candle closed just before `now`: judge the candles that open from that close onwards
        from_time=now - now % 900, checked_until=None, candles=0,
        close_at=a.get("close_at"),
        state="pending" if "STOP" in status else "open", R=None, pnl_usd=None, closed_time=None))
    _save(items)


def _step(it: dict, bar, t: int | None = None) -> bool:
    """Apply one closed 15m candle (opened at unix time t) to a signal. True when the signal is finished."""
    buy = it["side"] == "BUY"
    if it.get("close_at") and t is not None and t >= it["close_at"] and it["state"] == "open":
        # time exit (London breakout): close at the open of the first candle at or after the close time
        risk = abs(it["entry"] - it["stop_loss"])
        r = round((bar["open"] - it["entry"]) / risk * (1 if buy else -1), 2) if risk else 0.0
        it["state"], it["R"] = "closed", r
        it["pnl_usd"] = round((it.get("risk_usd") or 0) * r, 2)
        return True
    it["candles"] += 1
    if it["state"] == "pending":
        if (buy and bar["high"] >= it["entry"]) or (not buy and bar["low"] <= it["entry"]):
            it["state"] = "open"      # triggered; this same candle can also hit the stop or target
        elif it["candles"] >= PENDING_CANDLES:
            it["state"], it["R"], it["pnl_usd"] = "not triggered", 0.0, 0.0
            return True
        else:
            return False
    hit_sl = bar["low"] <= it["stop_loss"] if buy else bar["high"] >= it["stop_loss"]
    hit_tp = bar["high"] >= it["take_profit"] if buy else bar["low"] <= it["take_profit"]
    if not (hit_sl or hit_tp):
        return False
    risk = abs(it["entry"] - it["stop_loss"])
    r = -1.0 if hit_sl else round(abs(it["take_profit"] - it["entry"]) / risk, 2) if risk else 0.0
    it["state"], it["R"] = ("lost" if hit_sl else "won"), r
    it["pnl_usd"] = round((it.get("risk_usd") or 0) * r, 2)
    return True


def update(m15: pd.DataFrame) -> list[dict]:
    """Check open signals against closed 15m candles (time = candle open, UTC). Returns newly finished ones."""
    items = load()
    live = [i for i in items if i["state"] in ("pending", "open")]
    if not live or m15 is None or not len(m15):
        return []
    secs = [int(t.timestamp()) for t in pd.to_datetime(m15["time"], utc=True)]
    done = []
    for it in live:
        start = max(it["from_time"], (it["checked_until"] or 0) + 1)
        for t, (_, bar) in zip(secs, m15.iterrows()):
            if t < start:
                continue
            it["checked_until"] = t
            if _step(it, bar, t):
                it["closed_time"] = t if it["state"] == "closed" else t + 900
                done.append(it)
                break
    _save(items)
    return done


def open_signal(name: str) -> bool:
    """True while a signal of this kind (e.g. "London breakout") is still pending or open."""
    return any(i.get("signal") == name and i["state"] in ("pending", "open") for i in load())


def summary(items: list[dict] | None = None) -> dict:
    items = load() if items is None else items
    closed = [i for i in items if i["state"] in ("won", "lost", "closed")]
    wins = sum(1 for i in closed if (i["R"] or 0) > 0)
    by_signal: dict[str, dict] = {}
    for i in closed:
        s = by_signal.setdefault(i.get("signal") or "?", {"trades": 0, "wins": 0, "R": 0.0})
        s["trades"] += 1
        s["wins"] += (i["R"] or 0) > 0
        s["R"] = round(s["R"] + i["R"], 2)
    return dict(
        signals=len(items), closed=len(closed), wins=wins, losses=len(closed) - wins,
        open=sum(1 for i in items if i["state"] in ("pending", "open")),
        not_triggered=sum(1 for i in items if i["state"] == "not triggered"),
        win_rate=round(wins / len(closed), 2) if closed else None,
        total_R=round(sum(i["R"] for i in closed), 2),
        avg_R=round(sum(i["R"] for i in closed) / len(closed), 2) if closed else None,
        pnl_usd=round(sum(i["pnl_usd"] or 0 for i in closed), 2),
        by_signal=by_signal)


def message(it: dict) -> str:
    """Phone alert when a signal finishes."""
    if it["state"] == "not triggered":
        return (f"⏹ {C.SYMBOL} {it['order']} at {it['entry']:.5f} was not triggered\n"
                f"The pending order was never reached within 4 hours. Cancel it in MT5 if you placed it.")
    won = (it["R"] or 0) > 0
    s = summary()
    what = ("closed at the end of its time (close it in MT5 if still open)" if it["state"] == "closed"
            else "hit take profit" if it["state"] == "won" else "hit stop loss")
    return (f"{'✅' if won else '❌'} {C.SYMBOL} {it['side']} {it['entry']:.5f} "
            f"{what}: {it['R']:+g}R"
            + (f" ({'+' if it['pnl_usd'] >= 0 else '-'}${abs(it['pnl_usd']):g} at the suggested size)" if it.get("risk_usd") else "")
            + f"\nAll signals so far: {s['wins']} won, {s['losses']} lost, {s['total_R']:+g}R")
