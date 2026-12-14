"""WhatsApp alerts through CallMeBot (free, for your own number). See README "WhatsApp alerts".

CallMeBot sends a WhatsApp message to the number that registered the key. Setup takes one
WhatsApp message to CallMeBot, which replies with your API key.
"""
from __future__ import annotations

import html
import logging
import re

import httpx

from . import config as C

log = logging.getLogger("signals.whatsapp")
API = "https://api.callmebot.com/whatsapp.php"


def enabled() -> bool:
    return bool(C.WHATSAPP_PHONE and C.WHATSAPP_APIKEY)


def to_whatsapp(text: str) -> str:
    """Telegram HTML -> WhatsApp formatting (*bold*, _italic_)."""
    text = re.sub(r"</?b>", "*", text)
    text = re.sub(r"</?i>", "_", text)
    return html.unescape(re.sub(r"<[^>]+>", "", text))


def send(text: str) -> bool:
    if not enabled():
        return False
    phone = re.sub(r"[^\d+]", "", C.WHATSAPP_PHONE)
    try:
        r = httpx.get(API, params={"phone": phone, "text": to_whatsapp(text), "apikey": C.WHATSAPP_APIKEY},
                      timeout=30)
        r.raise_for_status()
        if "error" in r.text.lower() and "queued" not in r.text.lower():
            log.warning("WhatsApp (CallMeBot) refused the message: %s", re.sub(r"<[^>]+>", " ", r.text)[:300])
            return False
        return True
    except Exception:
        log.warning("WhatsApp send failed", exc_info=True)
        return False
