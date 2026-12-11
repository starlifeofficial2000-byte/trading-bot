import os


def _f(name, default):
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return float(default)


SYMBOL = os.getenv("SYMBOL", "GBP/USD")
ACCOUNT_BALANCE = _f("ACCOUNT_BALANCE", 100)
RISK_PERCENT = _f("RISK_PERCENT", 1)
REFRESH_MINUTES = _f("REFRESH_MINUTES", 15)
TWELVEDATA_API_KEY = os.getenv("TWELVEDATA_API_KEY", "")
FINNHUB_API_KEY = os.getenv("FINNHUB_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
DASHBOARD_USER = os.getenv("DASHBOARD_USER", "daniel")
DASHBOARD_PASSWORD = os.getenv("DASHBOARD_PASSWORD", "")
AI_MODEL = os.getenv("AI_MODEL", "claude-opus-5-5")

PIP = 0.0001                 # GBP/USD pip size
PIP_VALUE_PER_LOT = 10.0     # USD per pip for 1.00 standard lot (USD is the quote currency)
MIN_LOT = 0.01
SPREAD_PIPS = 1.5            # assumed spread + slippage buffer
MIN_RR = 2.0                 # book: only take trades with at least 2:1 reward to risk
