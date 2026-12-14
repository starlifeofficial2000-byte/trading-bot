import os
import re


def _env(name: str, default: str = "") -> str:
    """Read a setting, ignoring a comment written after it on the same line
    (e.g. `FINNHUB_API_KEY=   # optional` means empty, not the comment)."""
    v = os.getenv(name, default) or ""
    v = re.split(r"(?:^|\s)#", v, maxsplit=1)[0].strip()
    return v.strip('"').strip("'")


def _f(name, default):
    try:
        return float(_env(name, str(default)) or default)
    except ValueError:
        return float(default)


SYMBOL = _env("SYMBOL", "GBP/USD")
ACCOUNT_BALANCE = _f("ACCOUNT_BALANCE", 100)
RISK_PERCENT = _f("RISK_PERCENT", 1)
TWELVEDATA_API_KEY = _env("TWELVEDATA_API_KEY", "")
FINNHUB_API_KEY = _env("FINNHUB_API_KEY", "")
ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY", "")
DASHBOARD_USER = _env("DASHBOARD_USER", "daniel")
DASHBOARD_PASSWORD = _env("DASHBOARD_PASSWORD", "")
# Phone alerts through Telegram (see README)
TELEGRAM_BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = _env("TELEGRAM_CHAT_ID", "")
# WhatsApp alerts through CallMeBot (see README). Phone in international format, e.g. +233241234567
WHATSAPP_PHONE = _env("WHATSAPP_PHONE", "")
WHATSAPP_APIKEY = _env("WHATSAPP_APIKEY", "")
# Phone app notifications through Firebase (see mobile_app/README.md)
FIREBASE_KEY_FILE = _env("FIREBASE_KEY_FILE", "firebase-key.json")
DATA_DIR = _env("DATA_DIR", "data")
# Live tick-by-tick price from Finnhub's websocket (needs FINNHUB_API_KEY). Finnhub's name for the pair.
STREAM_SYMBOL = _env("STREAM_SYMBOL", "OANDA:" + SYMBOL.replace("/", "_"))
AI_MODEL = _env("AI_MODEL", "claude-opus-5-5")

PIP = 0.0001                 # GBP/USD pip size
PIP_VALUE_PER_LOT = 10.0     # USD per pip for 1.00 standard lot (USD is the quote currency)
MIN_LOT = 0.01
SPREAD_PIPS = 1.5            # assumed spread + slippage buffer
MIN_RR = 2.0                 # book: only take trades with at least 2:1 reward to risk
