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
# Money limits in US dollars: each suggested trade risks at most RISK_PER_TRADE_USD if its stop loss
# is hit, and all signals of one day together risk at most DAILY_RISK_USD (the day resets at 00:00 UTC,
# which is midnight in Ghana).
RISK_PER_TRADE_USD = _f("RISK_PER_TRADE_USD", 40)
DAILY_RISK_USD = _f("DAILY_RISK_USD", 100)
TWELVEDATA_API_KEY = _env("TWELVEDATA_API_KEY", "")
FINNHUB_API_KEY = _env("FINNHUB_API_KEY", "")
ANTHROPIC_API_KEY = _env("ANTHROPIC_API_KEY", "")
DASHBOARD_USER = _env("DASHBOARD_USER", "daniel")
DASHBOARD_PASSWORD = _env("DASHBOARD_PASSWORD", "")
# Phone alerts through Telegram (see README)
TELEGRAM_BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = _env("TELEGRAM_CHAT_ID", "")
# Phone app notifications through Firebase (see mobile_app/README.md)
FIREBASE_KEY_FILE = _env("FIREBASE_KEY_FILE", "firebase-key.json")
DATA_DIR = _env("DATA_DIR", "data")
# Live tick-by-tick price from Finnhub's websocket (needs FINNHUB_API_KEY). Finnhub's name for the pair.
STREAM_SYMBOL = _env("STREAM_SYMBOL", "OANDA:" + SYMBOL.replace("/", "_"))
# Only suggest trades while these sessions are open: london, newyork (comma separated).
# Empty or "all" = any time the market is open.
TRADING_SESSIONS = _env("TRADING_SESSIONS", "london")
# Extra stop loss room beyond the signal candle's tail, in multiples of the 15m ATR(14)
# (the average 15m candle range). 0 = the book's tight stop right at the tail.
STOP_ATR = _f("STOP_ATR", 0)
# Only trade the way the daily chart trends (1 = on, 0 = off).
DAILY_TREND = _env("DAILY_TREND", "1") not in ("0", "false", "no", "off")
# Second setup next to the book: a fresh 1H supply/demand zone in the trend direction also gives a signal (1 = on, 0 = off).
SUPPLY_DEMAND = _env("SUPPLY_DEMAND", "1") not in ("0", "false", "no", "off")
AI_MODEL = _env("AI_MODEL", "claude-opus-5-5")

PIP = 0.0001                 # GBP/USD pip size
PIP_VALUE_PER_LOT = 10.0     # USD per pip for 1.00 standard lot (USD is the quote currency)
MIN_LOT = 0.01
SPREAD_PIPS = 1.5            # assumed spread + slippage buffer
MIN_RR = 2.0                 # book: only take trades with at least 2:1 reward to risk
