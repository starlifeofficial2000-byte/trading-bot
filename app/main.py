"""Web app: refreshes the analysis every few minutes and shows it on a password-protected dashboard."""
from __future__ import annotations

import asyncio
import logging
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates

from . import ai, config as C, data, engine

log = logging.getLogger("signals")
app = FastAPI(title="GBP/USD signals")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
security = HTTPBasic()

STATE: dict = {"analysis": None, "ai": None, "calendar": [], "headlines": [], "updated": None, "error": None}
_last_ai = {"t": 0.0, "status": None}
_lock = asyncio.Lock()


def auth(creds: HTTPBasicCredentials = Depends(security)):
    if not C.DASHBOARD_PASSWORD:
        raise HTTPException(500, "Set DASHBOARD_PASSWORD in .env before running the website")
    ok = secrets.compare_digest(creds.username, C.DASHBOARD_USER) and \
        secrets.compare_digest(creds.password, C.DASHBOARD_PASSWORD)
    if not ok:
        raise HTTPException(401, "Wrong user name or password", headers={"WWW-Authenticate": "Basic"})


def _refresh_sync(force_ai: bool = False):
    w1 = data.candles("1week", 150)
    d1 = data.candles("1day", 300)
    h4 = data.candles("4h", 400)
    m15 = data.candles("15min", 200)
    events = data.calendar()
    heads = data.headlines()
    res = engine.analyse(w1, d1, h4, m15, news_block=data.news_block(events)).to_dict()
    STATE.update(analysis=res, calendar=events, headlines=heads, error=None,
                 updated=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    # Ask the AI when there is a new setup, every 4 hours, or when asked (keeps API costs low).
    if force_ai or res["status"] != _last_ai["status"] or time.time() - _last_ai["t"] > 4 * 3600:
        STATE["ai"] = ai.review(res, events, heads)
        _last_ai.update(t=time.time(), status=res["status"])


async def refresh(force_ai: bool = False):
    async with _lock:
        try:
            await asyncio.to_thread(_refresh_sync, force_ai)
        except Exception as e:
            log.exception("refresh failed")
            STATE["error"] = str(e)


async def _loop():
    while True:
        await refresh()
        await asyncio.sleep(C.REFRESH_MINUTES * 60)


@app.on_event("startup")
async def _start():
    asyncio.create_task(_loop())


@app.get("/", response_class=HTMLResponse, dependencies=[Depends(auth)])
async def home(request: Request):
    return templates.TemplateResponse(request, "index.html", {"symbol": C.SYMBOL, "balance": C.ACCOUNT_BALANCE,
                                                              "risk": C.RISK_PERCENT, "minutes": C.REFRESH_MINUTES})


@app.get("/api/state", dependencies=[Depends(auth)])
async def state():
    return STATE


@app.post("/api/refresh", dependencies=[Depends(auth)])
async def manual_refresh():
    await refresh(force_ai=True)
    return STATE


@app.get("/health")
async def health():
    return {"ok": True, "updated": STATE["updated"], "error": STATE["error"]}
