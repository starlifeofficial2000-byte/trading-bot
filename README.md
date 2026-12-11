# GBP/USD trade assistant

A website that analyses GBP/USD with the rules from *The Candlestick Trading Bible*
(see [PLAYBOOK.md](PLAYBOOK.md)) and tells you when there is a setup: buy or sell,
entry, stop loss (SL), take profit (TP) and lot size for your account.

**It does not place trades.** You check the chart and place the order yourself in MetaTrader 5.
These are suggestions, not financial advice. No system wins every trade.

## How it decides
Every 15 minutes it:
1. Downloads weekly, daily, 4H and 15m candles.
2. **Trend:** reads market structure top-down (weekly → daily → 4H). Choppy or conflicting = no trade.
3. **Level:** finds support/resistance from swing points, the 21 and 8 moving averages, and the 50–61.8% Fibonacci zone. Price must be at one of them.
4. **Signal:** looks for a pin bar, engulfing bar, inside bar or inside bar false breakout on the last closed 4H candle, then the 15m candle, in the trend direction.
5. **Plan:** stop beyond the signal candle, target at the next level, only if reward ≥ 2 × risk.
6. **Risk:** lot size for 1% of your balance. It warns you if even 0.01 lot is too much.
7. **News:** blocks new trades 60 min before / 30 min after high-impact GBP or USD news.
8. **AI second opinion (optional):** Claude reads the playbook, the result, the calendar and headlines, and says agree / caution / stay out. It never changes the numbers.

## Keys you need
| Key | What for | Cost |
|---|---|---|
| `TWELVEDATA_API_KEY` | live prices ([twelvedata.com](https://twelvedata.com)) | free plan is enough |
| `FINNHUB_API_KEY` | forex headlines ([finnhub.io](https://finnhub.io)) | free, optional |
| `ANTHROPIC_API_KEY` | AI second opinion ([console.anthropic.com](https://console.anthropic.com)) | pay per use, optional, roughly a few cents per review |

## Run it on your VPS (Ubuntu)
```bash
# 1. install Docker (once)
curl -fsSL https://get.docker.com | sh
# 2. get the code
git clone https://github.com/starlifeofficial2000-byte/trading-bot.git && cd trading-bot
# 3. add your keys and a password
cp .env.example .env && nano .env
# 4. start it (it restarts by itself after a reboot)
docker compose up -d --build
```
Open `http://<your-vps-ip>:8000` and log in with `DASHBOARD_USER` / `DASHBOARD_PASSWORD`.
To update later: `git pull && docker compose up -d --build`.

For a proper `https://` address, put it behind a domain with Caddy or Nginx. Your password is sent with every page, so use https before you rely on it from public Wi-Fi.

## Test the rules on past data
Export GBP/USD **M15** history from MetaTrader 5 (View → Symbols → Bars → GBPUSD, M15 → Request → Export) and run:
```bash
pip install -r requirements.txt
python backtest.py GBPUSD_M15.csv --balance 100 --risk 1
```
It prints win rate, total R, the balance curve and results per signal type, and saves every trade to `trades.csv`.

## Run the checks
```bash
python -m pytest -q
```
