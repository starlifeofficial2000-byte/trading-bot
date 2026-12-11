# GBP/USD trade assistant

A website that analyses GBP/USD with the rules from *The Candlestick Trading Bible*
(see [PLAYBOOK.md](PLAYBOOK.md)) and tells you when there is a setup: buy or sell,
entry, stop loss (SL), take profit (TP) and lot size for your account.

**It does not place trades.** You check the chart and place the order yourself in MetaTrader 5.
These are suggestions, not financial advice. No system wins every trade.

## How it decides
Right after every 15-minute candle closes (:00, :15, :30, :45 plus 45 seconds) it:
1. Downloads the new 15m candle (4H, daily and weekly only when a new one has closed).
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
**First, get a free web name:** log in at [duckdns.org](https://www.duckdns.org), add a sub domain
(for example `danielfx`), type your **VPS IP** in the *current ip* box, click *update ip*,
and copy the **token** shown at the top of the page.

```bash
# 1. install Docker (once)
curl -fsSL https://get.docker.com | sh
# 2. get the code
git clone https://github.com/starlifeofficial2000-byte/trading-bot.git && cd trading-bot
# 3. add your keys, a password, DOMAIN, DUCKDNS_TOKEN and HTTPS_PORT
cp .env.example .env && nano .env
# 4. open the website port (only if you use the ufw firewall)
sudo ufw allow 8443
# 5. start it (it restarts by itself after a reboot)
docker compose up -d --build
```
Open `https://<DOMAIN>:8443` and log in with `DASHBOARD_USER` / `DASHBOARD_PASSWORD`.

Caddy gets a free Let's Encrypt certificate through DuckDNS (a DNS check), so it does not
need ports 80 or 443 and works next to other websites on the same server.
The first start builds Caddy and gets the certificate, which can take a few minutes.
To see what it is doing: `docker compose logs -f caddy`.

## Update to a new version
```bash
cd trading-bot
git pull
docker compose up -d --build
```

## Install it as an app
Https is required, so use the `https://<DOMAIN>:8443` address.
- **Android (Chrome):** open the site, tap ⋮ → *Install app* (or *Add to Home screen*).
- **iPhone (Safari):** tap Share → *Add to Home Screen*.
- **Laptop (Chrome or Edge):** click the *Install app* button on the page, or the install icon in the address bar.

## API usage (free Twelve Data plan: 800 calls/day)
About 580 calls a day: one 15m candle download per close (96), 4H/daily/weekly when they close (~8),
and the live price every 3 minutes (480). Nothing is downloaded on weekends when forex is closed.
Each *Refresh now* click uses 2 more.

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
