"""Phone alerts through a Telegram bot and/or the Flutter phone app (Firebase push, see push.py).

Two kinds of alert:
  - HEADS-UP: the trend is clear and price has reached a key level in the trend direction.
    Only the candle signal is missing, so a trade may come soon. Open MT5 and watch.
  - SIGNAL:   all the book's rules are met. Entry, stop loss, take profit and lot size included.

Each alert is sent once. The same heads-up is not repeated for 4 hours.
"""
from __future__ import annotations

import html
import logging
import time

import httpx

import re

from . import config as C, push

log = logging.getLogger("signals.notify")
API = "https://api.telegram.org/bot{token}/{method}"
HEADS_UP_COOLDOWN = 4 * 3600

_sent: dict[str, float] = {}       # alert key -> time sent
_chat = {"id": C.TELEGRAM_CHAT_ID}


def enabled() -> bool:
    """Telegram is set up."""
    return bool(C.TELEGRAM_BOT_TOKEN)


def any_enabled() -> bool:
    return enabled() or push.enabled()


def plain(text: str) -> str:
    """Telegram HTML -> plain text for phone notifications."""
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def send_all(text: str, kind: str = "info") -> bool:
    """Send to Telegram and to the phone app. True if at least one got it."""
    lines = plain(text).strip().split("\n", 1)
    title, body = lines[0], (lines[1].strip() if len(lines) > 1 else "")
    sent_tg = send(text)
    sent_push = push.send(title, body, kind) > 0
    return sent_tg or sent_push


def _call(method: str, **params) -> dict:
    r = httpx.post(API.format(token=C.TELEGRAM_BOT_TOKEN, method=method), json=params, timeout=15)
    r.raise_for_status()
    return r.json()


def chat_id() -> str:
    """Use TELEGRAM_CHAT_ID if set; otherwise the chat of whoever last messaged the bot."""
    if _chat["id"]:
        return _chat["id"]
    try:
        for upd in reversed(_call("getUpdates").get("result", [])):
            chat = (upd.get("message") or {}).get("chat") or {}
            if chat.get("type") == "private":
                _chat["id"] = str(chat["id"])
                log.info("Telegram chat id found: %s (put it in .env as TELEGRAM_CHAT_ID)", _chat["id"])
                break
    except Exception:
        log.warning("Telegram getUpdates failed", exc_info=True)
    return _chat["id"]


def send(text: str) -> bool:
    if not enabled():
        return False
    cid = chat_id()
    if not cid:
        log.warning("No Telegram chat yet: send any message to your bot first")
        return False
    try:
        _call("sendMessage", chat_id=cid, text=text, parse_mode="HTML", disable_web_page_preview=True)
        return True
    except Exception:
        log.warning("Telegram send failed", exc_info=True)
        return False


def _fmt(x, d):
    return "-" if x is None else f"{x:.{d}f}"


def build_alert(a: dict) -> tuple[str, str, bool] | None:
    """Return (key, message, is_signal) for the analysis, or None when there is nothing to say."""
    sym = html.escape(a.get("symbol", C.SYMBOL))
    d = a.get("decimals", 5)
    unit = a.get("unit", "pips")
    checks = a.get("checklist", [])
    trend_ok = bool(checks) and checks[0]["ok"]
    level_ok = len(checks) > 1 and checks[1]["ok"]

    if a["status"] != "WAIT":
        p = a.get("position") or {}
        size = p.get("size_text") or (f"{p['lots']} lots" if p.get("ok") else "too risky for your 1% rule")
        order = "Pending order" if "STOP" in a["status"] else "Entry"
        msg = (f"🚨 <b>{sym} {html.escape(a['status'])}</b>\n"
               f"{html.escape(a.get('signal') or '')} on {html.escape(a.get('signal_tf') or '')}\n\n"
               f"{order}: <b>{_fmt(a.get('entry'), d)}</b>\n"
               f"Stop loss: {_fmt(a.get('stop_loss'), d)} ({a.get('stop_dist', a.get('stop_pips'))} {unit})\n"
               f"Take profit: {_fmt(a.get('take_profit'), d)} ({a.get('target_dist', a.get('target_pips'))} {unit})\n"
               f"Reward:risk {a.get('reward_risk')}:1\n"
               f"Size: {html.escape(str(size))}, risking ${p.get('risk_usd', '-')}\n\n"
               f"Why: {html.escape('; '.join(a.get('zone', [])))}\n"
               f"Check the chart in MT5 before you trade.")
        key = f"signal:{a['status']}:{a.get('entry')}"
        return key, msg, True

    if trend_ok and level_ok and not a.get("signal"):
        bias = a.get("bias", "")
        side = a.get("side")
        if not side:
            return None
        msg = (f"👀 <b>{sym} heads-up: possible {side}</b>\n"
               f"{html.escape(bias)}\n"
               f"Price {_fmt(a.get('price'), d)} is at: {html.escape('; '.join(a.get('zone', [])))}\n\n"
               f"Waiting for a candle signal (pin bar, engulfing, inside bar). "
               f"You'll get another alert if it comes.")
        if a.get("news_block"):
            msg += f"\n⚠️ News soon: {html.escape(a['news_block'])}"
        key = f"headsup:{side}"
        return key, msg, False
    return None


def maybe_alert(a: dict) -> str | None:
    """Send an alert if this analysis deserves one we haven't sent yet. Returns the key sent."""
    if not any_enabled():
        return None
    alert = build_alert(a)
    if not alert:
        return None
    key, msg, is_signal = alert
    now = time.time()
    last = _sent.get(key)
    if last and (is_signal or now - last < HEADS_UP_COOLDOWN):
        return None
    if send_all(msg, "signal" if is_signal else "headsup"):
        _sent[key] = now
        return key
    return None
