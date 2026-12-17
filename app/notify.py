"""Phone alerts through a Telegram bot and/or the Flutter phone app (Firebase push, see push.py).

Two kinds of alert:
  - HEADS-UP: the trend is clear and price has reached a key level in the trend direction.
    Only the candle signal is missing, so a trade may come soon. Open MT5 and watch.
  - SIGNAL:   all the book's rules are met. Entry, stop loss, take profit and lot size included.

Each alert is sent once. The same heads-up is not repeated for 4 hours.
"""
from __future__ import annotations

import html
import json
import logging
import time
from pathlib import Path

import httpx

import re

from . import config as C, push, results

log = logging.getLogger("signals.notify")
API = "https://api.telegram.org/bot{token}/{method}"
HEADS_UP_COOLDOWN = 4 * 3600

_sent: dict[str, float] = {}       # alert key -> time sent
_logged: dict[str, float] = {}     # alert key -> time written to the history
HISTORY_FILE = Path(C.DATA_DIR) / "alerts.json"
HISTORY_MAX = 100
CHAT_FILE = Path(C.DATA_DIR) / "telegram_chat_id"   # remembers the auto-detected chat across restarts


def _saved_chat() -> str:
    try:
        return CHAT_FILE.read_text().strip()
    except OSError:
        return ""


_chat = {"id": C.TELEGRAM_CHAT_ID or _saved_chat()}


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
    """Use TELEGRAM_CHAT_ID if set; otherwise the chat of whoever last messaged the bot.
    The detected chat is saved in data/ because Telegram only keeps messages for 24 hours:
    without it, every restart or update of the server lost the chat and alerts stopped."""
    if _chat["id"]:
        return _chat["id"]
    _chat["id"] = _saved_chat()
    if _chat["id"]:
        return _chat["id"]
    try:
        for upd in reversed(_call("getUpdates").get("result", [])):
            chat = (upd.get("message") or {}).get("chat") or {}
            if chat.get("type") == "private":
                _chat["id"] = str(chat["id"])
                log.info("Telegram chat id found: %s (saved in %s)", _chat["id"], CHAT_FILE)
                try:
                    CHAT_FILE.parent.mkdir(parents=True, exist_ok=True)
                    CHAT_FILE.write_text(_chat["id"])
                except OSError:
                    log.warning("Could not save the Telegram chat id", exc_info=True)
                break
    except Exception:
        log.warning("Telegram getUpdates failed", exc_info=True)
    return _chat["id"]


def send(text: str) -> bool:
    if not enabled():
        return False
    cid = chat_id()
    if not cid:
        log.error("Telegram alert NOT sent: no chat yet. Send any message to your bot, "
                  "or put TELEGRAM_CHAT_ID in .env")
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
        size = p.get("size_text") or (f"{p['lots']} lots" if p.get("ok") else "over your risk limit")
        order = "Pending order" if "STOP" in a["status"] else "Entry"
        msg = (f"🚨 <b>{sym} {html.escape(a['status'])}</b>\n"
               f"{html.escape(a.get('signal') or '')} on {html.escape(a.get('signal_tf') or '')}\n\n"
               f"{order}: <b>{_fmt(a.get('entry'), d)}</b>\n"
               f"Stop loss: {_fmt(a.get('stop_loss'), d)} ({a.get('stop_dist', a.get('stop_pips'))} {unit})\n"
               f"Take profit: {_fmt(a.get('take_profit'), d)} ({a.get('target_dist', a.get('target_pips'))} {unit})\n"
               f"Reward:risk {a.get('reward_risk')}:1\n"
               + (f"Close by: {time.strftime('%H:%M', time.gmtime(a['close_at']))} UTC (Ghana time) if still open\n" if a.get("close_at") else "") +
               f"Size: {html.escape(str(size))}, risking ${p.get('risk_usd', '-')}\n\n"
               f"Why: {html.escape('; '.join(a.get('zone', [])))}\n"
               + (f"⚠️ {html.escape(a['risk_warning'])}\n" if a.get("risk_warning") else "") +
               f"Check the chart in MT5 before you trade.")
        return signal_key(a["status"], a.get("entry")), msg, True

    if a.get("session_block"):   # outside London / New York: no heads-ups either
        return None
    if trend_ok and level_ok and a.get("daily_ok", True) and not a.get("signal"):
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


def signal_key(status: str, entry) -> str:
    return f"signal:{status}:{entry}"


def risk_spent_today(now: float | None = None) -> dict[str, float]:
    """Dollars risked by each signal sent today (00:00 UTC onwards), by signal key.
    The bot cannot see your broker, so every signal counts as a trade you took."""
    day = time.gmtime(now or time.time())[:3]
    spent = {}
    for item in history():
        if item.get("kind") == "signal" and time.gmtime(item.get("time", 0))[:3] == day:
            key = item.get("key") or signal_key(item.get("status"), item.get("entry"))
            spent.setdefault(key, float(item.get("risk_usd") or 0))   # first send counts
    return spent


def history() -> list[dict]:
    """Past heads-ups and signals (newest last), shown as arrows on the app's chart."""
    try:
        return json.loads(HISTORY_FILE.read_text())
    except (FileNotFoundError, ValueError):
        return []


def _due(book: dict, key: str, is_signal: bool, now: float) -> bool:
    last = book.get(key)
    return not (last and (is_signal or now - last < HEADS_UP_COOLDOWN))


def record(a: dict, key: str, is_signal: bool):
    item = {"time": int(time.time()), "kind": "signal" if is_signal else "headsup",
            "status": a.get("status"), "side": a.get("side") or (a.get("status") or "").split(" ")[0],
            "price": a.get("price"), "entry": a.get("entry"), "stop_loss": a.get("stop_loss"),
            "take_profit": a.get("take_profit"), "signal": a.get("signal"), "key": key}
    if is_signal:
        p = a.get("position") or {}
        item.update(lots=p.get("lots"), risk_usd=p.get("risk_usd") if p.get("ok") else 0)
        results.add(a, key)   # follow what this signal does next (results tracker)
    try:
        HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        HISTORY_FILE.write_text(json.dumps((history() + [item])[-HISTORY_MAX:]))
    except OSError:
        log.warning("Could not save alert history", exc_info=True)


def maybe_alert(a: dict) -> str | None:
    """Send an alert if this analysis deserves one we haven't sent yet. Returns the key sent.
    Every new heads-up and signal is also saved to the history, even with no phone set up."""
    alert = build_alert(a)
    if not alert:
        return None
    key, msg, is_signal = alert
    now = time.time()
    if _due(_logged, key, is_signal, now):
        _logged[key] = now
        record(a, key, is_signal)
    if not any_enabled() or not _due(_sent, key, is_signal, now):
        return None
    if send_all(msg, "signal" if is_signal else "headsup"):
        _sent[key] = now
        return key
    return None
