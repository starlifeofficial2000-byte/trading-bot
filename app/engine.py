"""Rule engine based on "The Candlestick Trading Bible" (see PLAYBOOK.md).

The book's method in three questions:
  1. The TREND  - what is the market doing? (trend / range / choppy) using top-down analysis
                  weekly -> daily -> 4H. Beginners trade WITH the trend only.
  2. The LEVEL  - where are the key levels? support/resistance from swing points,
                  the 21 (and 8) moving average, 50%-61.8% Fibonacci retracement.
  3. The SIGNAL - a pin bar, engulfing bar, inside bar, or inside bar false breakout
                  at the level, in the direction of the trend.
  Then: stop loss beyond the pattern, target at the next support/resistance,
  only trade if reward >= 2 x risk. Lot size keeps the loss at the stop within Daniel's
  dollar limits ($40 per trade, $100 a day by default, see config.py).

Daniel analyses on 4H and enters on 15m, so the 4H (plus daily/weekly) decides
direction and the zone, and the 15m chart gives the entry candle inside that zone.
All inputs are pandas DataFrames with columns: time, open, high, low, close
(oldest first, last row = last CLOSED candle).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd

from . import config as C


# ---------------------------------------------------------------- indicators

def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.rolling(n, min_periods=1).mean()


def sma(s: pd.Series, n: int) -> pd.Series:
    return s.rolling(n, min_periods=n).mean()


def swings(df: pd.DataFrame, k: int = 3):
    """Swing highs/lows: a bar whose high (low) is the highest (lowest) of k bars each side."""
    hi, lo = df["high"].to_numpy(), df["low"].to_numpy()
    highs, lows = [], []
    for i in range(k, len(df) - k):
        if hi[i] == hi[i - k:i + k + 1].max():
            highs.append((i, hi[i]))
        if lo[i] == lo[i - k:i + k + 1].min():
            lows.append((i, lo[i]))
    return highs, lows


# ---------------------------------------------------------------- 1. the trend

def market_structure(df: pd.DataFrame, k: int = 3) -> str:
    """'up' (higher highs + higher lows), 'down' (lower highs + lower lows),
    'range' (neither, with clear boundaries) or 'choppy' (no clear boundaries, lots of noise)."""
    if len(df) < 30:
        return "unknown"
    highs, lows = swings(df, k)
    if len(highs) < 2 or len(lows) < 2:
        return "unknown"
    (_, h1), (_, h2) = highs[-2], highs[-1]
    (_, l1), (_, l2) = lows[-2], lows[-1]
    if h2 > h1 and l2 > l1:
        return "up"
    if h2 < h1 and l2 < l1:
        return "down"
    # Choppy: price keeps crossing its 21 MA inside a tight band
    recent = df.tail(40)
    ma = sma(df["close"], 21).tail(40)
    crosses = int((np.sign(recent["close"] - ma).diff().abs() > 0).sum())
    band = (recent["high"].max() - recent["low"].min()) / max(atr(df).iloc[-1], 1e-9)
    if crosses >= 10 and band < 6:
        return "choppy"
    return "range"


# ---------------------------------------------------------------- 2. the levels

def key_levels(frames: list[pd.DataFrame], tol: float) -> list[dict]:
    """Horizontal support/resistance from swing points of the given time frames,
    merged when closer than `tol`. More touches = stronger level."""
    pts = []
    for df in frames:
        if df is None or len(df) < 10:
            continue
        hs, ls = swings(df, 2)
        pts += [p for _, p in hs] + [p for _, p in ls]
    pts.sort()
    levels: list[dict] = []
    for p in pts:
        if levels and p - levels[-1]["price"] <= tol:
            lv = levels[-1]
            lv["price"] = (lv["price"] * lv["touches"] + p) / (lv["touches"] + 1)
            lv["touches"] += 1
        else:
            levels.append({"price": p, "touches": 1})
    return [{"price": round(l["price"], 5), "touches": l["touches"]} for l in levels]


def fib_zone(df: pd.DataFrame, trend: str) -> tuple[float, float] | None:
    """50%-61.8% retracement of the last impulse move in the trend direction."""
    highs, lows = swings(df, 3)
    if not highs or not lows:
        return None
    hi_i, hi = highs[-1]
    lo_i, lo = lows[-1]
    move = hi - lo
    if trend == "up" and lo_i < hi_i:
        return (hi - 0.618 * move, hi - 0.5 * move)
    if trend == "down" and hi_i < lo_i:
        return (lo + 0.5 * move, lo + 0.618 * move)
    return None


def supply_demand_zone(h1: pd.DataFrame, want: int, lo: float, hi: float,
                       lookback: int = 500, impulse: float = 1.5, pad_atr: float = 0.3) -> dict | None:
    """Fresh 1H demand zone (want=+1) or supply zone (want=-1) that price (lo..hi) is touching.

    A zone is a 1H "base" candle (body at most half its range) followed by a strong move away:
    within two candles price closes more than `impulse` x ATR(14) beyond the base candle.
    Fresh = price came back to it at most once before (not counting the last 2 hours, which is
    the current visit). Zones from the last `lookback` hours count. Returns {'low', 'high', 'time'} or None."""
    if h1 is None or len(h1) < 20:
        return None
    o, h, l, c = (h1[k].to_numpy() for k in ("open", "high", "low", "close"))
    a = atr(h1).to_numpy()
    n = len(h1)
    pad = pad_atr * a[-1]
    for k in range(n - 3, max(14, n - lookback) - 1, -1):
        if abs(c[k] - o[k]) > 0.5 * (h[k] - l[k]):
            continue
        if want == 1 and not (c[k + 2] - h[k] > impulse * a[k] and c[k + 1] > o[k + 1]):
            continue
        if want == -1 and not (l[k] - c[k + 2] > impulse * a[k] and c[k + 1] < o[k + 1]):
            continue
        zlo, zhi = l[k], h[k]
        seen = (l[k + 3:max(k + 3, n - 2)] <= zhi) if want == 1 else (h[k + 3:max(k + 3, n - 2)] >= zlo)
        visits = int(np.sum(np.diff(np.r_[0, seen.astype(int)]) == 1))
        if visits > 1:
            continue
        if lo <= zhi + pad and hi >= zlo - pad:
            return dict(low=round(float(zlo), 5), high=round(float(zhi), 5), time=str(h1["time"].iloc[k]))
    return None


# ---------------------------------------------------------------- 3. the signal

def candle_pattern(df: pd.DataFrame) -> dict | None:
    """Look at the last closed candle(s) for the book's four entry signals.
    Returns {'name', 'direction' (+1 buy / -1 sell), 'high', 'low'} or None."""
    if len(df) < 3:
        return None
    c, p, m = df.iloc[-1], df.iloc[-2], df.iloc[-3]
    rng = c["high"] - c["low"]
    if rng <= 0:
        return None
    body = abs(c["close"] - c["open"])
    upper = c["high"] - max(c["open"], c["close"])
    lower = min(c["open"], c["close"]) - c["low"]

    # Inside bar false breakout: previous bar inside the mother bar, last bar pokes
    # outside the mother bar and closes back inside it (stop hunt).
    if p["high"] < m["high"] and p["low"] > m["low"]:
        if c["low"] < m["low"] and m["low"] < c["close"] < m["high"]:
            return dict(name="Inside bar false breakout (bullish)", direction=1, high=c["high"], low=c["low"])
        if c["high"] > m["high"] and m["low"] < c["close"] < m["high"]:
            return dict(name="Inside bar false breakout (bearish)", direction=-1, high=c["high"], low=c["low"])

    # Pin bar: long tail (>= 2/3 of the range), small body (<= 1/3).
    if body <= rng / 3:
        if lower >= 2 * rng / 3:
            return dict(name="Bullish pin bar", direction=1, high=c["high"], low=c["low"])
        if upper >= 2 * rng / 3:
            return dict(name="Bearish pin bar", direction=-1, high=c["high"], low=c["low"])

    # Engulfing bar: opposite colours, second body covers the first body entirely.
    pb_hi, pb_lo = max(p["open"], p["close"]), min(p["open"], p["close"])
    cb_hi, cb_lo = max(c["open"], c["close"]), min(c["open"], c["close"])
    if cb_hi >= pb_hi and cb_lo <= pb_lo and (cb_hi - cb_lo) > (pb_hi - pb_lo):
        if p["close"] < p["open"] and c["close"] > c["open"]:
            return dict(name="Bullish engulfing bar", direction=1, high=c["high"], low=min(c["low"], p["low"]))
        if p["close"] > p["open"] and c["close"] < c["open"]:
            return dict(name="Bearish engulfing bar", direction=-1, high=max(c["high"], p["high"]), low=c["low"])

    # Inside bar: last bar inside the previous (mother) bar. Trade the breakout of the
    # mother bar in the trend direction; stop beyond the other side of the mother bar.
    if c["high"] < p["high"] and c["low"] > p["low"]:
        return dict(name="Inside bar", direction=0, high=p["high"], low=p["low"])
    return None


# ---------------------------------------------------------------- money management

def lot_size(max_risk_usd: float, stop_pips: float, limit: str = "") -> dict:
    """Biggest lot (in 0.01 steps) whose loss at the stop loss is at most max_risk_usd."""
    raw = max_risk_usd / (stop_pips * C.PIP_VALUE_PER_LOT) if stop_pips > 0 and max_risk_usd > 0 else 0
    lots = math.floor(raw / C.MIN_LOT + 1e-9) * C.MIN_LOT
    if lots < C.MIN_LOT:
        min_risk = C.MIN_LOT * C.PIP_VALUE_PER_LOT * stop_pips
        return dict(lots=0.0, risk_usd=round(max(max_risk_usd, 0), 2), ok=False,
                    note=(f"Stop is {stop_pips:.1f} pips. The smallest trade (0.01 lot) would risk "
                          f"${min_risk:.2f}, more than the ${max(max_risk_usd, 0):.2f} allowed{limit}. Skip it."))
    return dict(lots=round(lots, 2), risk_usd=round(float(lots * C.PIP_VALUE_PER_LOT * stop_pips), 2), ok=True, note="")


def risk_budget(per_trade: float, daily: float, used_today: float) -> dict:
    """Dollar limits. Every trade is sized to the per-trade limit. The daily limit only warns:
    Daniel wants signals shown even after the day's signals have risked it all."""
    def n(x):  # 40.0 -> 40 so the website and app show "$40", not "$40.0"
        x = round(float(x), 2)
        return int(x) if x.is_integer() else x
    left = max(daily - used_today, 0.0)
    return dict(per_trade=n(per_trade), daily=n(daily), used_today=n(used_today), left_today=n(left),
                over_daily=used_today + 1e-9 >= daily)


# ---------------------------------------------------------------- the full analysis

@dataclass
class Analysis:
    status: str = "WAIT"              # BUY, SELL, BUY STOP, SELL STOP (pending order) or WAIT
    headline: str = ""
    bias: str = ""
    side: str | None = None           # direction the book allows right now: BUY, SELL or None
    structure: dict = field(default_factory=dict)
    price: float = 0.0
    zone: list = field(default_factory=list)       # confluence reasons price is at a level
    signal: str | None = None
    signal_tf: str | None = None
    entry: float | None = None
    stop_loss: float | None = None
    take_profit: float | None = None
    stop_pips: float | None = None
    target_pips: float | None = None
    reward_risk: float | None = None
    position: dict = field(default_factory=dict)
    risk: dict = field(default_factory=dict)        # dollar limits: per_trade, daily, used_today, left_today
    trade_status: str | None = None   # BUY / SELL / BUY STOP / SELL STOP the plan is for, even if blocked
    risk_warning: str | None = None   # set when today's signals already reached the daily limit
    checklist: list = field(default_factory=list)   # [{"rule", "ok", "detail"}]
    levels: list = field(default_factory=list)
    ma21: float | None = None
    ma8: float | None = None
    fib: list | None = None
    news_block: str | None = None
    session_block: str | None = None  # set outside the London / New York sessions
    session: str = ""                 # which session is open now, for the website and app
    daily_ok: bool = True             # False when the daily trend filter blocks this direction
    sd_zone: dict | None = None       # the 1H supply/demand zone price is at, if any
    close_at: int | None = None       # London breakout: close the trade at this time (unix, UTC) if still open

    def to_dict(self):
        return asdict(self)


def _closed_at(df: pd.DataFrame) -> pd.Timestamp | None:
    """Time the last candle closed (its open time + the candle length)."""
    if len(df) < 2:
        return None
    t = pd.to_datetime(df["time"])
    return t.iloc[-1] + (t.iloc[-1] - t.iloc[-2])


def fresh_4h(h4: pd.DataFrame, m15: pd.DataFrame) -> bool:
    """True right after a 4H candle closes, before a newer 15m candle has closed.
    The book enters at the close of the signal candle, so a 4H signal is only acted on then,
    not again on every 15m check for the next four hours."""
    h4_end, m15_end = _closed_at(h4), _closed_at(m15)
    return h4_end is None or m15_end is None or m15_end <= h4_end


def _near(price: float, level: float, tol: float) -> bool:
    return abs(price - level) <= tol


def analyse(w1: pd.DataFrame, d1: pd.DataFrame, h4: pd.DataFrame, m15: pd.DataFrame,
            news_block: str | None = None, session_block: str | None = None, session: str = "",
            risk_per_trade: float = C.RISK_PER_TRADE_USD,
            daily_risk: float = C.DAILY_RISK_USD, risk_used_today: float = 0.0,
            stop_atr: float = C.STOP_ATR, daily_trend: bool = C.DAILY_TREND,
            h1: pd.DataFrame | None = None, supply_demand: bool | None = None) -> Analysis:
    """risk_used_today = dollars already risked by today's earlier signals (see notify.risk_spent_today).
    stop_atr = extra room beyond the signal candle's tail, in multiples of the 15m ATR (see config.STOP_ATR).
    daily_trend = only trade in the direction the daily chart is trending (see config.DAILY_TREND).
    h1 = closed 1H candles, used for supply and demand zones when supply_demand is on (config.SUPPLY_DEMAND)."""
    if supply_demand is None:
        supply_demand = C.SUPPLY_DEMAND
    a = Analysis(news_block=news_block, session_block=session_block, session=session)
    a.risk = risk_budget(risk_per_trade, daily_risk, risk_used_today)
    a.price = float(m15["close"].iloc[-1]) if len(m15) else float(h4["close"].iloc[-1])
    atr4 = float(atr(h4).iloc[-1])
    tol = 0.35 * atr4

    # 1. TREND (top-down)
    s = {"weekly": market_structure(w1), "daily": market_structure(d1), "4h": market_structure(h4)}
    a.structure = s
    trend = s["4h"]
    conflict = (trend == "up" and s["daily"] == "down") or (trend == "down" and s["daily"] == "up")
    if trend in ("up", "down") and not conflict:
        direction = 1 if trend == "up" else -1
        a.bias = "Look for BUYS (4H uptrend)" if direction == 1 else "Look for SELLS (4H downtrend)"
    elif trend == "range":
        direction = 0
        a.bias = "Range: buy at support, sell at resistance"
    else:
        direction = None
        a.bias = "No trade: " + ("4H and daily disagree" if conflict else f"4H market is {trend}")
    a.checklist.append(dict(rule="Clear market (trend or range, not choppy)", ok=direction is not None,
                            detail=f"Weekly {s['weekly']}, daily {s['daily']}, 4H {s['4h']}"))

    # 2. LEVELS
    a.levels = key_levels([d1.tail(250), h4.tail(300)], tol=0.5 * atr4)
    ma21 = sma(h4["close"], 21).iloc[-1]
    ma8 = sma(h4["close"], 8).iloc[-1]
    a.ma21 = None if pd.isna(ma21) else round(float(ma21), 5)
    a.ma8 = None if pd.isna(ma8) else round(float(ma8), 5)
    fz = fib_zone(h4, trend) if direction else None
    a.fib = [round(fz[0], 5), round(fz[1], 5)] if fz else None

    support = [l for l in a.levels if l["price"] < a.price]
    resist = [l for l in a.levels if l["price"] > a.price]
    near_sup = [l for l in support if _near(a.price, l["price"], tol)]
    near_res = [l for l in resist if _near(a.price, l["price"], tol)]

    want = direction  # +1 buy, -1 sell, 0 range (decided by the level)
    if direction == 0:
        want = 1 if near_sup else (-1 if near_res else None)
    a.side = {1: "BUY", -1: "SELL"}.get(want)
    if want == 1:
        if near_sup:
            a.zone.append(f"At support {near_sup[-1]['price']:.5f} ({near_sup[-1]['touches']} touches)")
    elif want == -1:
        if near_res:
            a.zone.append(f"At resistance {near_res[0]['price']:.5f} ({near_res[0]['touches']} touches)")
    if direction in (1, -1):
        if a.ma21 and _near(a.price, a.ma21, tol):
            a.zone.append(f"Pulled back to the 21 MA ({a.ma21:.5f})")
        if fz and fz[0] - tol <= a.price <= fz[1] + tol:
            a.zone.append(f"In the 50-61.8% Fibonacci zone ({fz[0]:.5f}-{fz[1]:.5f})")
    a.checklist.append(dict(rule="Price at a key level (S/R, 21 MA or 50-61.8% Fib)", ok=bool(a.zone),
                            detail="; ".join(a.zone) or "Price is between levels: wait for a pullback"))

    # Daily trend filter: the trade must go the same way as the daily chart's trend (higher highs and
    # higher lows for buys, lower highs and lower lows for sells). Top-down analysis from the book;
    # on 4 years of MT5 data this was the filter that held up on years it was not tuned on.
    if daily_trend:
        a.daily_ok = (want == 1 and s["daily"] == "up") or (want == -1 and s["daily"] == "down")
        a.checklist.append(dict(rule="Daily chart trends the same way", ok=a.daily_ok,
                                detail=f"Daily {s['daily']}" + ("" if a.daily_ok or not a.side else f": no {a.side.lower()}s")))

    # Supply and demand: a second setup next to the book. Price at a fresh 1H demand zone (buys) or
    # supply zone (sells), in the trend direction, gives a signal even without a candle pattern.
    # On 4 years of MT5 data, book OR zone: 2.7 trades a week, +112R net vs +77R for the book alone.
    if supply_demand:
        lo3, hi3 = float(m15["low"].tail(3).min()), float(m15["high"].tail(3).max())
        a.sd_zone = supply_demand_zone(h1, want, lo3, hi3) if want in (1, -1) else None
        kind = "demand" if want == 1 else "supply"
        a.checklist.append(dict(rule="Fresh 1H supply/demand zone (second setup, not required)", ok=a.sd_zone is not None,
                                optional=True,
                                detail=(f"At {kind} zone {a.sd_zone['low']:.5f}-{a.sd_zone['high']:.5f}" if a.sd_zone
                                        else ("No 1H candles" if h1 is None else f"No fresh {kind} zone here") if want in (1, -1)
                                        else "No direction yet")))

    # 3. SIGNAL: 4H candle first (stronger), then 15m entry candle
    sig, tf = None, None
    for frame, name in ((h4, "4H"), (m15, "15m")):
        if name == "4H" and not fresh_4h(h4, m15):
            continue  # that 4H candle closed earlier: its entry (the close) has passed
        p = candle_pattern(frame)
        if p and p["direction"] == 0 and want in (1, -1):
            p["direction"] = want  # inside bar: trade its breakout in the trend direction
        if p and want in (1, -1) and p["direction"] == want:
            sig, tf = p, name
            break
    if sig is None and supply_demand and a.sd_zone and direction is not None and want in (1, -1):
        # Supply/demand setup when the book has no candle signal: enter now, stop beyond the far
        # side of the zone, same 2:1 target rule as the book.
        z = a.sd_zone
        if (want == 1 and a.price > z["low"]) or (want == -1 and a.price < z["high"]):
            sig, tf = dict(name="Supply/demand zone", direction=want,
                           high=max(z["high"], a.price), low=min(z["low"], a.price)), "1H zone"
            if not a.zone:
                a.zone.append(f"At a fresh 1H {'demand' if want == 1 else 'supply'} zone ({z['low']:.5f}-{z['high']:.5f})")
    a.signal, a.signal_tf = (sig["name"], tf) if sig else (None, None)
    a.checklist.append(dict(rule="Candle signal with the trend (pin bar, engulfing, inside bar, false breakout)",
                            ok=sig is not None,
                            detail=f"{sig['name']} on {tf}" if sig else "No signal on the last closed 15m candle or a 4H candle that just closed"))

    # News filter
    a.checklist.append(dict(rule="No high-impact GBP/USD news close by", ok=not news_block,
                            detail=news_block or "Clear"))
    # Session filter: London and New York only (TRADING_SESSIONS in .env)
    a.checklist.append(dict(rule="London or New York session open", ok=not session_block,
                            detail=session_block or session or "Open"))

    if not (direction is not None and a.zone and sig and want in (1, -1) and a.daily_ok):
        a.status = "WAIT"
        a.headline = a.bias if direction is None else "Waiting: " + next(c["detail"] for c in a.checklist if not c["ok"] and not c.get("optional"))
        return a

    # Trade plan: entry at the close of the signal candle (aggressive entry in the book),
    # stop beyond the pattern + spread buffer, target = next opposing key level.
    buf = C.SPREAD_PIPS * C.PIP
    # Volatility room: the book puts the stop beyond the tail; we also leave stop_atr x the 15m ATR
    # beyond it, so normal 15m noise does not stop the trade out minutes after entry.
    room = stop_atr * float(atr(m15).iloc[-1]) if len(m15) else 0.0
    entry = a.price
    pending = sig["name"] == "Inside bar"
    if pending:  # book: enter on the breakout of the mother bar, not before
        entry = sig["high"] + buf if want == 1 else sig["low"] - buf
    if want == 1:
        sl = sig["low"] - buf - room
        targets = [l["price"] for l in resist if l["price"] > entry + buf]
    else:
        sl = sig["high"] + buf + room
        targets = [l["price"] for l in reversed(support) if l["price"] < entry - buf]
    # The stop sits beyond the signal candle's tail. If price is already past it, the signal has failed.
    tail = sl + want * room  # the stop right at the tail, before the volatility room
    if (want == 1 and tail >= entry) or (want == -1 and tail <= entry):
        a.status = "WAIT"
        a.headline = f"Waiting: price already went past the {sig['name'].lower()}'s stop, so the signal has failed"
        return a
    risk = abs(entry - sl)
    tp = next((t for t in targets if abs(t - entry) >= C.MIN_RR * risk), None)
    first_target = targets[0] if targets else None
    if tp is None and not targets:
        tp = entry + want * C.MIN_RR * risk  # open space: no level in the way, use 2R
    a.entry, a.stop_loss = round(entry, 5), round(sl, 5)
    a.stop_pips = round(risk / C.PIP, 1)

    rr_ok = tp is not None and (first_target is None or abs(first_target - entry) >= C.MIN_RR * risk)
    if tp is not None:
        a.take_profit = round(tp, 5)
        a.target_pips = round(abs(tp - entry) / C.PIP, 1)
        a.reward_risk = round(abs(tp - entry) / risk, 2)
    a.checklist.append(dict(rule="Reward at least 2 x risk before the next level", ok=rr_ok,
                            detail=(f"{a.reward_risk}:1" if a.reward_risk else "No room") +
                            (f" (next level {first_target:.5f} is too close)" if not rr_ok and first_target else "")))
    r = a.risk
    a.position = lot_size(r["per_trade"], a.stop_pips, f" (${r['per_trade']:g} per trade)")
    a.checklist.append(dict(rule=f"Risk at most ${r['per_trade']:g} per trade", ok=a.position["ok"],
                            detail=a.position["note"] or f"{a.position['lots']} lots, risking ${a.position['risk_usd']:g}"))
    if r["over_daily"]:
        a.risk_warning = (f"Today's signals already risked ${r['used_today']:g}, your ${r['daily']:g} daily limit. "
                          "This one passed every book rule, but taking it is your choice.")
    a.trade_status = ("BUY" if want == 1 else "SELL") + (" STOP" if pending else "")

    if not rr_ok:
        a.status, a.headline = "WAIT", "Signal found but reward is under 2:1. Skip it."
    elif news_block:
        a.status, a.headline = "WAIT", f"Signal found but news is close: {news_block}"
    elif session_block:
        a.status, a.headline = "WAIT", f"Signal found but it is {session_block[0].lower() + session_block[1:]}. Skip it."
    elif not a.position["ok"]:
        a.status, a.headline = "WAIT", "Signal found but the stop is too wide for your $" + f"{r['per_trade']:g} limit. Skip it."
    else:
        a.status = a.trade_status
        a.headline = f"{a.status} setup: {sig['name']} on {tf} " + ("; ".join(a.zone))
        if a.sd_zone and not any("1H" in r for r in a.zone):
            a.zone.append(f"At a fresh 1H {'demand' if want == 1 else 'supply'} zone ({a.sd_zone['low']:.5f}-{a.sd_zone['high']:.5f})")
    return a
