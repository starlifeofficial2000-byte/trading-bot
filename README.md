# GBP/USD trade assistant

A website that analyses GBP/USD with the rules from *The Candlestick Trading Bible*
(see [PLAYBOOK.md](PLAYBOOK.md)) and tells you when there is a setup: buy or sell,
entry, stop loss (SL), take profit (TP) and lot size for your account.

**It does not place trades.** You check the chart and place the order yourself in MetaTrader 5.
These are suggestions, not financial advice. No system wins every trade.

## How it decides
Right after every 15-minute candle closes (:00, :15, :30, :45 plus 45 seconds) it:
1. Downloads the new 15m candle (4H, daily and weekly only when a new one has closed).
2. **Trend:** reads market structure top-down (weekly → daily → 4H). Choppy or conflicting = no trade. The daily chart must also be trending the same way as the trade (`DAILY_TREND=1`, set `0` to turn off).
3. **Level:** finds support/resistance from swing points, the 21 and 8 moving averages, and the 50–61.8% Fibonacci zone. Price must be at one of them.
4. **Signal:** looks for a pin bar, engulfing bar, inside bar or inside bar false breakout on the last closed 4H candle, then the 15m candle, in the trend direction.
4b. **Supply and demand (second setup):** if the book has no candle signal, a fresh 1H demand zone (for buys) or supply zone (for sells) in the trend direction also gives a signal. A zone is a small 1H base candle followed by a strong move away (more than 1.5 × ATR within 2 hours), visited at most once since. Stop goes beyond the far side of the zone. Turn off with `SUPPLY_DEMAND=0` (saves 24 Twelve Data calls a day).
5. **Plan:** stop just beyond the signal candle's tail (the book's stop), target at the next level, only if reward ≥ 2 × risk. `STOP_ATR` in `.env` can add extra room in 15m ATRs (default `0`; wider stops tested worse on 4 years of data).
6. **Risk:** lot size so a trade loses at most $40 at its stop loss, and all of one day's signals risk at most $100 together (change with `RISK_PER_TRADE_USD` and `DAILY_RISK_USD` in `.env`). The day resets at 00:00 UTC. The bot can't see your broker, so it counts every signal it sends as a trade you took. Signals that pass every book rule are still shown after the day's $100 is used, with a ⚠️ warning on the site, app and alert.
7. **Sessions:** only suggests trades (and heads-ups) while the London session is open (08:00-17:00 London time: 08:00-17:00 Ghana time in winter, 07:00-16:00 in summer). Change with `TRADING_SESSIONS` in `.env` (`london`, `newyork`, `london,newyork` or `all`). On 4 years of data, New York afternoon signals lost money.
8. **News:** blocks new trades 60 min before / 30 min after high-impact GBP or USD news.
9. **AI second opinion (optional):** Claude reads the playbook, the result, the calendar and headlines, and says agree / caution / stay out. It never changes the numbers.
9b. **London breakout (own setup, not from the book):** between 07:00 and 12:00 UTC (Ghana time), when a 15m candle closes above the highest high of the last 24 hours (BUY) or below the lowest low (SELL), and the daily close is on the same side of its 20-day EMA. Entry at once, stop 1 × the 1H ATR (about 14 pips), target 4 × the 1H ATR, and close the trade at 20:00 UTC if neither is hit (the alert says "Close by"). One breakout trade at a time. It was found by testing many ideas on Daniel's 4 years of MT5 data (tuned on 2023-24, checked on 2025-26); pullback, mean-reversion and machine-learning ideas all lost on the unseen years, this one did not. `STRATEGY` in `.env` picks the setups: `both` (default, book first, breakout when the book has nothing), `book` or `breakout`. Settings: `BREAKOUT_CANDLES`, `BREAKOUT_START_UTC`, `BREAKOUT_END_UTC`, `BREAKOUT_STOP_ATR`, `BREAKOUT_TARGET_ATR`, `BREAKOUT_EXIT_UTC`.
10. **Results tracker:** every signal it sends is followed on the 15m chart until it hits its stop loss or take profit (a pending order not reached in 4 hours counts as not triggered). Each result goes to your phone, and the website's "Results of past signals" card shows the win rate and total R. Saved in `data/results.json`; the full list is at `/api/results`.

## Keys you need
| Key | What for | Cost |
|---|---|---|
| `TWELVEDATA_API_KEY` | live prices ([twelvedata.com](https://twelvedata.com)) | free plan is enough |
| `FINNHUB_API_KEY` | live tick-by-tick chart and forex headlines ([finnhub.io](https://finnhub.io)) | free, recommended |
| `ANTHROPIC_API_KEY` | AI second opinion ([console.anthropic.com](https://console.anthropic.com)) | pay per use, optional, roughly a few cents per review |

## Run it on your VPS (Ubuntu)
```bash
# 1. install Docker (once)
curl -fsSL https://get.docker.com | sh
# 2. get the code
git clone https://github.com/starlifeofficial2000-byte/trading-bot.git && cd trading-bot
# 3. add your keys and a password
cp .env.example .env && nano .env
# 4. open the website port (only if you use the ufw firewall)
sudo ufw allow 8000
# 5. start it (it restarts by itself after a reboot)
docker compose up -d --build
```
Open `http://<your-vps-ip>:8000` and log in with `DASHBOARD_USER` / `DASHBOARD_PASSWORD`.

### Optional: https on port 8443
Needed only for the phone "Install app" option. Get a free name at [duckdns.org](https://www.duckdns.org)
pointing to your VPS IP, set `DOMAIN`, `DUCKDNS_TOKEN` and `HTTPS_PORT=8443` in `.env`, then run
`docker compose --profile https up -d --build` and open `https://<DOMAIN>:8443`.
Caddy gets the certificate through DuckDNS, so ports 80 and 443 stay free for other apps.

## Update to a new version
```bash
cd trading-bot
git pull
docker compose up -d --build
```

## Phone alerts (Telegram, free)
You get two kinds of message:
- 👀 **Heads-up:** the trend is clear and price has reached a key level. Only the candle signal is missing, so watch MT5. (At most once every 4 hours per direction.)
- 🚨 **Signal:** all rules met, with entry, stop loss, take profit and lot size.

Setup:
1. In Telegram, open **@BotFather**, send `/newbot`, pick any name and a username ending in `bot`.
2. Copy the token it gives you into `.env` as `TELEGRAM_BOT_TOKEN=...`.
3. Open your new bot in Telegram and press **Start** (or send it any message).
4. Restart: `docker compose up -d --build`, then press **Test phone alert** on the website.

The server remembers your chat in `data/telegram_chat_id`, so alerts keep coming after restarts and updates.
If alerts ever stop, send any message to your bot and press **Test phone alert** again
(or put your chat id in `.env` as `TELEGRAM_CHAT_ID=...`).

## Phone app with notifications (Flutter, Android)
A real Android app in `mobile_app/` shows the signal and live price and sends phone notifications
for every heads-up and signal. Setup steps: [mobile_app/README.md](mobile_app/README.md).

## Install it as an app
Full "Install app" needs the https setup above. On plain http you can still add a home-screen shortcut
(Chrome ⋮ → *Add to Home screen*, Safari Share → *Add to Home Screen*).
With https:
- **Android (Chrome):** open the site, tap ⋮ → *Install app* (or *Add to Home screen*).
- **iPhone (Safari):** tap Share → *Add to Home Screen*.
- **Laptop (Chrome or Edge):** click the *Install app* button on the page, or the install icon in the address bar.

## API usage (free Twelve Data plan: 800 calls/day)
About 680 calls a day: one 15m candle download per close (96, which also gives the live price),
4H/daily/weekly when they close (~8), and the live price every 2.5 minutes (576).
The phone app's chart builds the still-open candle from these, so it costs nothing extra.
With `FINNHUB_API_KEY` set, the live price streams tick by tick from Finnhub's free websocket
(`OANDA:GBP_USD`, change with `STREAM_SYMBOL`) and the 2.5-minute Twelve Data price calls stop while
it works, so usage drops to about 105 calls a day. If Finnhub sends nothing for 90 seconds, the server
goes back to the 2.5-minute price by itself. The chart label shows which one is running:
"● live" (stream) or "● every 2.5 min". Nothing is downloaded on weekends when forex is closed.
Each *Refresh now* click uses 2 more.

## Test the rules on past data
Export GBP/USD **M15** history from MetaTrader 5 (View → Symbols → Bars → GBPUSD, M15 → Request → Export) and run:
```bash
pip install -r requirements.txt
python backtest.py GBPUSD_M15.csv --balance 100 --risk-trade 40 --risk-day 100
# compare stop widths: --stop-atr 0 (book tail, default), 0.5, 1
```
Results on Daniel's MT5 data (Dec 2022 to Dec 2026, London session, daily trend filter, book stop, book OR supply/demand setups, 0.5 pip spread taken off): 561 trades (2.7 a week), 29% win rate, +0.20R a trade, +112R in total, worst drawdown 27R. Past results do not guarantee future ones.

It prints win rate, total R, the balance curve and results per signal type, and saves every trade to `trades.csv`.

The London breakout has its own replay:
```bash
python backtest_breakout.py GBPUSD_M15.csv --cost 1.0   # cost = spread + slippage in pips per trade
```
On the same data with 1 pip of costs: 308 trades (1.5 a week), 25% win rate (wins are big: target is 4 × the stop), +55R, worst drawdown 24R; 2023 +4R, 2024 +18R, 2025 +40R, 2026 -5R. Book system and breakout together (both running): about 4 trades a week, +127R at 1 pip, every year positive. Past results do not guarantee future ones.

## Run the checks
```bash
python -m pytest -q
```
