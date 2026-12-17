"""Web app: re-checks the market right after every 15-minute candle closes and shows the result
on a password-protected dashboard that can be installed as an app (PWA)."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import Body, FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.templating import Jinja2Templates

from . import ai, breakout, config as C, data, engine, notify, push, results, sessions, stream

log = logging.getLogger("signals")
app = FastAPI(title="GBP/USD signals")
# Lets the phone app run in Chrome on your PC for testing (flutter run -d chrome, any localhost port).
# Only localhost may call the API from another page, and it still needs your login token.
app.add_middleware(CORSMiddleware, allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
                   allow_methods=["*"], allow_headers=["Authorization", "Content-Type"])
HERE = Path(__file__).parent
STATIC = HERE / "static"
templates = Jinja2Templates(directory=str(HERE / "templates"))

STATE: dict = {"analysis": None, "ai": None, "calendar": [], "headlines": [], "updated": None,
               "next_check": None, "live_price": None, "live_time": None, "market_open": True, "error": None,
               "alerts": notify.any_enabled(), "last_alert": None, "results": None}
_cache: dict = {}            # interval -> (bucket, DataFrame)
_last_ai = {"t": 0.0, "status": None}
_lock = asyncio.Lock()

# How long each candle lasts, used to re-download a time frame only after a new candle has closed.
PERIOD = {"15min": 900, "1h": 3600, "4h": 4 * 3600, "1day": 86400, "1week": 86400}  # weekly: check once a day
SIZE = {"15min": 200, "1h": 600, "4h": 400, "1day": 300, "1week": 150}
CANDLE_DELAY = 45     # seconds after a candle closes before asking for it (lets the data provider catch up)
PRICE_EVERY = 150     # live price every 2.5 minutes (see README "API usage")


# ------------------------------------------------------------------ login (cookie, works in installed apps)

COOKIE = "session"
COOKIE_DAYS = 30


def _sign(expiry: int) -> str:
    key = hashlib.sha256(("signals:" + C.DASHBOARD_PASSWORD).encode()).digest()
    mac = hmac.new(key, f"{C.DASHBOARD_USER}:{expiry}".encode(), hashlib.sha256).hexdigest()
    return f"{expiry}.{mac}"


def _logged_in(request: Request) -> bool:
    # The website uses a cookie; the phone app sends the same token as "Authorization: Bearer ..."
    tok = request.cookies.get(COOKIE, "")
    auth = request.headers.get("authorization", "")
    if not tok and auth.lower().startswith("bearer "):
        tok = auth[7:].strip()
    try:
        expiry = int(tok.split(".")[0])
    except ValueError:
        return False
    return expiry > time.time() and secrets.compare_digest(tok, _sign(expiry))


def require_login(request: Request):
    if not C.DASHBOARD_PASSWORD:
        raise HTTPException(500, "Set DASHBOARD_PASSWORD in .env before running the website")
    if not _logged_in(request):
        raise HTTPException(401, "Please log in")


# ------------------------------------------------------------------ data refresh

def market_open(now: datetime) -> bool:
    """Forex is closed from Friday 22:00 to Sunday 22:00 UTC."""
    wd, h = now.weekday(), now.hour
    return not (wd == 5 or (wd == 4 and h >= 22) or (wd == 6 and h < 22))


def _bucket(interval: str, ts: float) -> int:
    return int((ts - CANDLE_DELAY) // PERIOD[interval])


def _candles(interval: str, force: bool = False):
    b = _bucket(interval, time.time())
    hit = _cache.get(interval)
    if hit and hit[0] == b and not force:
        return hit[1]
    df = data.candles(interval, SIZE[interval])
    _cache[interval] = (b, df)
    return df


def _track_results(m15):
    """Results tracker: settle earlier signals with the new candles and tell the phone."""
    try:
        for it in results.update(m15):
            if notify.any_enabled():
                notify.send_all(results.message(it), "result")
        STATE["results"] = results.summary()
    except Exception:
        log.warning("results tracker failed", exc_info=True)


def _refresh_sync(force: bool = False):
    m15 = _candles("15min", force)
    _track_results(m15)
    h4, d1, w1 = _candles("4h"), _candles("1day"), _candles("1week")
    # 1H candles: supply/demand zones and the breakout's ATR (one extra call per hour)
    h1 = _candles("1h") if (C.SUPPLY_DEMAND and C.USE_BOOK) or C.USE_BREAKOUT else None
    events = data.calendar()
    heads = data.headlines()
    news = data.news_block(events)
    spent = notify.risk_spent_today()

    def run_book(used):
        now = datetime.now(timezone.utc)
        return engine.analyse(w1, d1, h4, m15, news_block=news, risk_used_today=used, h1=h1,
                              session_block=sessions.block(now), session=sessions.status(now))

    def run_breakout(used):
        return breakout.analyse(d1, h1, m15, news_block=news, risk_used_today=used,
                                busy=results.open_signal(breakout.NAME))

    def run(skip_key=None):
        """Book and/or London breakout (config.STRATEGY). A breakout signal is shown when the book has none."""
        used = sum(v for k, v in spent.items() if k != skip_key)
        book = run_book(used) if C.USE_BOOK else None
        brk = run_breakout(used) if C.USE_BREAKOUT else None
        if book is None:
            return brk
        if brk is None:
            return book
        if book.status == "WAIT" and brk.status != "WAIT":
            brk.levels, brk.ma21, brk.ma8, brk.structure = book.levels, book.ma21, book.ma8, book.structure
            return brk
        book.checklist.append(dict(rule="London breakout (second setup, not required)", ok=brk.status != "WAIT",
                                   optional=True, detail=brk.headline))
        return book

    a = run()
    key = notify.signal_key(a.trade_status, a.entry) if a.trade_status else None
    if key in spent:  # this signal was already sent and counted: don't count it against itself
        a = run(skip_key=key)
    res = a.to_dict()
    STATE.update(analysis=res, calendar=events, headlines=heads, error=None,
                 updated=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    sent = notify.maybe_alert(res)
    # show what is left today including the signal just shown (it is sent and counted once)
    res["risk"] = engine.risk_budget(C.RISK_PER_TRADE_USD, C.DAILY_RISK_USD, sum(notify.risk_spent_today().values()))
    if sent:
        STATE["last_alert"] = {"key": sent, "time": STATE["updated"]}
    # Ask the AI when the signal changes, every 4 hours, or when asked (keeps API costs low).
    if force or res["status"] != _last_ai["status"] or time.time() - _last_ai["t"] > 4 * 3600:
        STATE["ai"] = ai.review(res, events, heads)
        _last_ai.update(t=time.time(), status=res["status"])


TICKS: deque = deque(maxlen=30000)   # (unix time, price) of recent live prices, for the forming candle


def _set_price(price: float | None, t: float | None = None):
    if price is None:
        return
    t = t or time.time()
    STATE["live_price"] = price
    STATE["live_time"] = datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds")
    TICKS.append((t, price))


def _price_sync():
    _set_price(data.live_price())


async def refresh(force: bool = False):
    async with _lock:
        try:
            await asyncio.to_thread(_refresh_sync, force)
            # the 15m download already holds the current price, so no extra price call is needed
            forming = _cache["15min"][1].attrs.get("forming") if "15min" in _cache else None
            if stream.live():
                pass                    # the Finnhub stream already has a fresher price
            elif forming:
                _set_price(forming["close"])
            else:
                await asyncio.to_thread(_price_sync)
        except Exception as e:
            log.exception("refresh failed")
            STATE["error"] = str(e)


def next_close(now: datetime) -> datetime:
    """The next 15-minute candle close (:00, :15, :30, :45) plus a short delay."""
    base = now.replace(second=0, microsecond=0, minute=(now.minute // 15) * 15)
    nxt = base + timedelta(seconds=CANDLE_DELAY)
    return nxt if nxt > now else nxt + timedelta(minutes=15)


async def _candle_loop():
    await refresh()
    while True:
        now = datetime.now(timezone.utc)
        nxt = next_close(now)
        STATE["next_check"] = nxt.isoformat(timespec="seconds")
        await asyncio.sleep((nxt - now).total_seconds())
        STATE["market_open"] = market_open(datetime.now(timezone.utc))
        if STATE["market_open"]:
            await refresh()


async def _price_loop():
    while True:
        await asyncio.sleep(PRICE_EVERY)
        # skip the Twelve Data call while the Finnhub stream is delivering ticks (saves API calls)
        if market_open(datetime.now(timezone.utc)) and not stream.live():
            try:
                await asyncio.to_thread(_price_sync)
            except Exception:
                log.warning("live price failed", exc_info=True)


@app.on_event("startup")
async def _start():
    asyncio.create_task(_candle_loop())
    asyncio.create_task(_price_loop())
    asyncio.create_task(stream.run(lambda t, p: _set_price(p, t)))


# ------------------------------------------------------------------ pages

@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request, error: str = ""):
    return templates.TemplateResponse(request, "login.html", {"symbol": C.SYMBOL, "error": error})


async def _check_password(username: str, password: str) -> bool:
    if not C.DASHBOARD_PASSWORD:
        raise HTTPException(500, "Set DASHBOARD_PASSWORD in .env before running the website")
    ok = secrets.compare_digest(username.strip().lower(), C.DASHBOARD_USER.lower()) and \
        secrets.compare_digest(password, C.DASHBOARD_PASSWORD)
    if not ok:
        await asyncio.sleep(1)  # slow down password guessing
    return ok


def _new_token() -> str:
    return _sign(int(time.time()) + COOKIE_DAYS * 86400)


@app.post("/login")
async def login(request: Request, username: str = Form(...), password: str = Form(...)):
    if not await _check_password(username, password):
        return RedirectResponse("/login?error=1", status_code=303)
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie(COOKIE, _new_token(), max_age=COOKIE_DAYS * 86400, httponly=True, samesite="lax",
                    secure=request.url.scheme == "https")
    return resp


@app.get("/logout")
async def logout():
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    return templates.TemplateResponse(request, "index.html", {"symbol": C.SYMBOL, "balance": C.ACCOUNT_BALANCE,
                                                              "risk_trade": C.RISK_PER_TRADE_USD,
                                                              "risk_day": C.DAILY_RISK_USD})


@app.get("/api/state")
async def state(request: Request):
    require_login(request)
    return STATE


@app.get("/api/results")
async def results_api(request: Request):
    """Every signal sent and what it did: newest first, with totals."""
    require_login(request)
    items = await asyncio.to_thread(results.load)
    return {"summary": results.summary(items), "items": items[::-1]}


@app.post("/api/refresh")
async def manual_refresh(request: Request):
    require_login(request)
    await refresh(force=True)
    return STATE


# ------------------------------------------------------------------ app files (public: no secrets in them)

@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


@app.get("/sw.js")
async def service_worker():
    return FileResponse(STATIC / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/icons/{name}")
async def icons(name: str):
    path = (STATIC / "icons" / name).resolve()
    if path.parent != (STATIC / "icons").resolve() or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


# ------------------------------------------------------------------ phone app

@app.post("/api/login")
async def api_login(body: dict = Body(...)):
    """Phone app login: returns a token the app sends with every request (valid 30 days)."""
    if not await _check_password(str(body.get("username", "")), str(body.get("password", ""))):
        raise HTTPException(401, "Wrong username or password")
    return {"token": _new_token(), "symbol": C.SYMBOL, "days": COOKIE_DAYS}


@app.post("/api/devices")
async def add_device(request: Request, body: dict = Body(...)):
    """The phone app sends its Firebase token here so it can get notifications."""
    require_login(request)
    token = str(body.get("token", "")).strip()
    if not (20 <= len(token) <= 4096):
        raise HTTPException(400, "Missing device token")
    n = await asyncio.to_thread(push.add_device, token)
    return {"ok": True, "devices": n, "push_ready": push.enabled()}


@app.delete("/api/devices")
async def remove_device(request: Request, body: dict = Body(...)):
    require_login(request)
    await asyncio.to_thread(push.remove_device, str(body.get("token", "")))
    return {"ok": True}


@app.get("/api/stream")
async def price_stream(request: Request):
    """Server-sent events: every new live price (at most twice a second), for the moving chart.
    Each event is JSON: {"p": price, "t": unix seconds, "live": true while Finnhub ticks arrive}."""
    require_login(request)

    async def events():
        last, idle = None, 0.0
        yield "retry: 5000\n\n"
        while not await request.is_disconnected():
            cur = (STATE["live_price"], STATE["live_time"])
            if cur[0] is not None and cur != last:
                last, idle = cur, 0.0
                t = TICKS[-1][0] if TICKS else time.time()
                yield f'data: {{"p": {cur[0]}, "t": {t:.3f}, "live": {"true" if stream.live() else "false"}}}\n\n'
            elif idle >= 15:
                idle = 0.0
                yield ": keep-alive\n\n"    # stops phones and proxies from closing a quiet connection
            await asyncio.sleep(0.5)
            idle += 0.5

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/push-status")
async def push_status(request: Request):
    require_login(request)
    return {**push.status(), "telegram": notify.enabled(), "stream": stream.STATUS | {"live": stream.live()}}


CHART_TF = {"15min": 96, "4h": 120, "1day": 120}   # candles shown: 24 hours of 15m, 20 days of 4H, ~4 months daily


@app.get("/api/chart")
async def chart(request: Request, tf: str = "15min"):
    """Recent candles (from memory, so no extra Twelve Data calls), the current trade plan and
    past heads-ups/signals, for the chart in the phone app."""
    require_login(request)
    if tf not in CHART_TF:
        raise HTTPException(400, "tf must be 15min, 4h or 1day")
    hit = _cache.get(tf)
    rows = []
    forming = False
    if hit is not None:
        df = hit[1].tail(CHART_TF[tf])
        rows = [[int(t.timestamp()), round(o, 5), round(h, 5), round(lo, 5), round(c, 5)]
                for t, o, h, lo, c in zip(df["time"], df["open"], df["high"], df["low"], df["close"])]
        live = forming_candle(rows, tf)
        if live:
            rows.append(live)
            forming = True
    a = STATE["analysis"] or {}
    plan = {k: a.get(k) for k in ("status", "entry", "stop_loss", "take_profit", "price")}
    return {"tf": tf, "candles": rows, "forming": forming, "streaming": stream.live(),
            "live_price": STATE["live_price"],
            "live_time": STATE["live_time"], "plan": plan, "markers": await asyncio.to_thread(notify.history)}


def forming_candle(rows: list, tf: str, now: float | None = None) -> list | None:
    """The candle that is still open, built from what we already have (no extra API calls):
    closed 15m candles and the 15m download's forming candle inside its time, plus live prices."""
    if len(rows) < 2 or not STATE["live_price"] or not market_open(datetime.now(timezone.utc)):
        return None
    now = now or time.time()
    step = rows[-1][0] - rows[-2][0]
    start = rows[-1][0] + step
    if now < start or now >= start + step:
        return None          # the last candle on the chart is not the one right before now
    prices: list[tuple[float, float, float, float]] = []   # (open, high, low, close) pieces in time order
    m15 = _cache.get("15min")
    if m15 is not None and tf != "15min":
        df = m15[1]
        for t, o, h, lo, c in zip(df["time"], df["open"], df["high"], df["low"], df["close"]):
            if t.timestamp() >= start:
                prices.append((o, h, lo, c))
    if m15 is not None:
        f = m15[1].attrs.get("forming")
        if f and f["time"].timestamp() >= start:
            prices.append((f["open"], f["high"], f["low"], f["close"]))
    for t, p in TICKS:
        if t >= start:
            prices.append((p, p, p, p))
    if not prices:
        prices = [(rows[-1][4],) * 4]
    o = prices[0][0]
    hi = max(x[1] for x in prices)
    lo = min(x[2] for x in prices)
    c = STATE["live_price"]
    return [int(start), round(o, 5), round(max(hi, c), 5), round(min(lo, c), 5), round(c, 5)]


@app.post("/api/test-alert")
async def test_alert(request: Request):
    require_login(request)
    if not notify.any_enabled():
        raise HTTPException(400, "Add TELEGRAM_BOT_TOKEN to .env or firebase-key.json for the phone app first")
    text = f"✅ Test from your {C.SYMBOL} assistant\nAlerts are working."
    tg = await asyncio.to_thread(notify.send, text) if notify.enabled() else False
    phones = await asyncio.to_thread(push.send, f"✅ Test from your {C.SYMBOL} assistant",
                                     "Alerts are working.", "test") if push.enabled() else 0
    if not tg and not phones:
        raise HTTPException(400, "Could not send. For Telegram: send any message to your bot first. "
                                 "For the app: log in on the phone and allow notifications.")
    problem = None
    if not phones:
        problem = ("Server has no firebase-key.json (or was not rebuilt after you uploaded it)"
                   if not push.enabled() else
                   "No phone registered: open the app menu > Why no notifications? > Register again"
                   if not push.devices() else push.LAST.get("error") or "Firebase did not accept it")
    return {"ok": True, "telegram": tg, "phones": phones, "push_problem": problem,
            "chat_id": notify.chat_id() if notify.enabled() else None}


@app.get("/health")
async def health():
    return {"ok": True, "updated": STATE["updated"], "error": STATE["error"]}
