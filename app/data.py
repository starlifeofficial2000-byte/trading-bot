"""Live data: candles (Twelve Data), economic calendar (Forex Factory weekly feed), headlines (Finnhub)."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx
import pandas as pd

from . import config as C

TD_URL = "https://api.twelvedata.com/time_series"
FF_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
FINNHUB_URL = "https://finnhub.io/api/v1/news"


def candles(interval: str, size: int = 300, symbol: str = C.SYMBOL) -> pd.DataFrame:
    """interval: 15min, 1h, 4h, 1day, 1week. Drops the still-forming candle so only closed candles are analysed."""
    if not C.TWELVEDATA_API_KEY:
        raise RuntimeError("TWELVEDATA_API_KEY is not set in .env")
    r = httpx.get(TD_URL, params=dict(symbol=symbol, interval=interval, outputsize=size + 1,
                                      apikey=C.TWELVEDATA_API_KEY, timezone="UTC"), timeout=20)
    r.raise_for_status()
    js = r.json()
    if js.get("status") != "ok":
        raise RuntimeError(f"Twelve Data error: {js.get('message', js)}")
    df = pd.DataFrame(js["values"])
    df["time"] = pd.to_datetime(df["datetime"], utc=True)
    for c in ("open", "high", "low", "close"):
        df[c] = df[c].astype(float)
    df = df.sort_values("time").reset_index(drop=True)[["time", "open", "high", "low", "close"]]
    closed = df.iloc[:-1].copy()  # last row is the candle that has not closed yet
    last = df.iloc[-1]
    # Keep the forming candle aside: its close is the current price (saves a separate price call)
    closed.attrs["forming"] = dict(time=last["time"], open=float(last["open"]), high=float(last["high"]),
                                   low=float(last["low"]), close=float(last["close"]))
    return closed


def calendar() -> list[dict]:
    """High and medium impact GBP/USD events this week."""
    try:
        r = httpx.get(FF_URL, timeout=15, headers={"User-Agent": "gbpusd-signals"})
        r.raise_for_status()
        events = r.json()
    except Exception as e:  # feed is rate limited; the dashboard keeps working without it
        return [{"error": f"Calendar unavailable: {e}"}]
    out = []
    for e in events:
        if e.get("country") in ("GBP", "USD") and e.get("impact") in ("High", "Medium"):
            out.append(dict(time=e["date"], currency=e["country"], impact=e["impact"], title=e["title"],
                            forecast=e.get("forecast", ""), previous=e.get("previous", "")))
    return out


def news_block(events: list[dict], before_min: int = 60, after_min: int = 30) -> str | None:
    """Book + common sense: don't open trades just before or after high-impact news."""
    now = datetime.now(timezone.utc)
    for e in events:
        if e.get("impact") != "High" or "time" not in e:
            continue
        try:
            t = datetime.fromisoformat(e["time"]).astimezone(timezone.utc)
        except ValueError:
            continue
        if now - timedelta(minutes=after_min) <= t <= now + timedelta(minutes=before_min):
            return f"{e['currency']} {e['title']} at {t:%H:%M} UTC"
    return None


def headlines(limit: int = 15) -> list[dict]:
    if not C.FINNHUB_API_KEY:
        return []
    try:
        r = httpx.get(FINNHUB_URL, params=dict(category="forex", token=C.FINNHUB_API_KEY), timeout=15)
        r.raise_for_status()
        items = r.json()
    except Exception as e:
        return [{"headline": f"News unavailable: {e}", "source": "", "url": "", "time": ""}]
    keys = ("GBP", "USD", "POUND", "STERLING", "DOLLAR", "FED", "BOE", "BANK OF ENGLAND", "INFLATION", "CABLE")
    picked = [i for i in items if any(k in (i.get("headline", "") + i.get("summary", "")).upper() for k in keys)]
    return [dict(headline=i["headline"], source=i.get("source", ""), url=i.get("url", ""),
                 time=datetime.fromtimestamp(i.get("datetime", 0), timezone.utc).isoformat())
            for i in (picked or items)[:limit]]


def live_price(symbol: str = C.SYMBOL) -> float | None:
    """Latest price (1 API credit). Shown on the dashboard between candle closes."""
    if not C.TWELVEDATA_API_KEY:
        return None
    r = httpx.get("https://api.twelvedata.com/price", params=dict(symbol=symbol, apikey=C.TWELVEDATA_API_KEY), timeout=15)
    r.raise_for_status()
    js = r.json()
    return float(js["price"]) if "price" in js else None
