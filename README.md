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

## WhatsApp alerts (free)
The same heads-up and signal messages can go to your own WhatsApp through
[CallMeBot](https://www.callmebot.com/blog/free-api-whatsapp-messages/) (free for personal use).
1. Open that CallMeBot page and save the phone number it shows in your phone's contacts
   (CallMeBot changes it sometimes, so take it from the page).
2. Send that contact this WhatsApp message: `I allow callmebot to send me messages`
3. It replies with your API key (it can take a few minutes). In `.env` set
   `WHATSAPP_PHONE=+233...` (your own number with country code) and `WHATSAPP_APIKEY=...`.
4. Restart: `docker compose up -d --build`, then press **Test phone alert** on the website.

To get alerts on WhatsApp only, leave `TELEGRAM_BOT_TOKEN=` empty. Telegram, WhatsApp and the phone
app can all run together.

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
python backtest.py GBPUSD_M15.csv --balance 100 --risk 1
```
It prints win rate, total R, the balance curve and results per signal type, and saves every trade to `trades.csv`.

## Run the checks
```bash
python -m pytest -q
```
