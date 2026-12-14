"""Tick-by-tick live price from Finnhub's free websocket (uses the FINNHUB_API_KEY you already have).

The server keeps one connection to Finnhub and passes every new price on to the website and the
phone app (see /api/stream in main.py). If Finnhub sends nothing (no key, the market is closed, or
your plan doesn't include forex), the server falls back to asking Twelve Data every 2.5 minutes.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Callable

import websockets

from . import config as C

log = logging.getLogger("signals.stream")
URL = "wss://ws.finnhub.io?token={token}"
STALE_AFTER = 90          # seconds without a tick before the stream counts as not working

STATUS = {"connected": False, "last_tick": 0.0, "ticks": 0, "error": None, "symbol": None}


def enabled() -> bool:
    return bool(C.FINNHUB_API_KEY)


def live() -> bool:
    """True while ticks are arriving, so the server can skip the slower Twelve Data price calls."""
    return STATUS["connected"] and time.time() - STATUS["last_tick"] < STALE_AFTER


def parse(msg: str) -> list[tuple[float, float]]:
    """Finnhub message -> [(unix seconds, price)]. Ignores pings and other messages."""
    try:
        js = json.loads(msg)
    except ValueError:
        return []
    if js.get("type") == "error":
        STATUS["error"] = str(js.get("msg"))[:200]
        return []
    if js.get("type") != "trade":
        return []
    out = []
    for d in js.get("data") or []:
        try:
            out.append((float(d["t"]) / 1000, float(d["p"])))
        except (KeyError, TypeError, ValueError):
            continue
    return out


async def run(on_price: Callable[[float, float], None]):
    """Stay connected forever (reconnects with a growing pause after errors)."""
    if not enabled():
        return
    STATUS["symbol"] = C.STREAM_SYMBOL
    wait = 5
    while True:
        try:
            async with websockets.connect(URL.format(token=C.FINNHUB_API_KEY), ping_interval=20,
                                          open_timeout=20) as ws:
                await ws.send(json.dumps({"type": "subscribe", "symbol": C.STREAM_SYMBOL}))
                STATUS.update(connected=True, error=None)
                log.info("Live price stream connected (%s)", C.STREAM_SYMBOL)
                wait = 5
                async for msg in ws:
                    for t, p in parse(msg):
                        STATUS["last_tick"] = time.time()
                        STATUS["ticks"] += 1
                        on_price(t, p)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            STATUS["error"] = f"{e.__class__.__name__}: {e}"[:200]
            log.warning("Live price stream dropped: %s (retry in %ss)", STATUS["error"], wait)
        STATUS["connected"] = False
        await asyncio.sleep(wait)
        wait = min(wait * 2, 300)
