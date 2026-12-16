# Playbook: GBP/USD rules from "The Candlestick Trading Bible"

This is the bot's "brain". The rule engine (`app/engine.py`) follows it, and the AI review reads it.
Edit it if your trading rules change.

## Every trade answers three questions
1. **The trend.** What is the market doing: trending, ranging or choppy?
2. **The level.** Where are the strongest support and resistance areas?
3. **The signal.** Is there a candlestick signal at that level, in the direction of the trend?

## 1. The trend (top-down analysis)
- Read structure on big time frames only: weekly, then daily, then 4H. Never judge the trend on small time frames.
- Uptrend = higher highs and higher lows. Downtrend = lower highs and lower lows.
- Range = price bouncing between clear support and resistance (at least 2 touches of each).
- Choppy = no clear direction and no clear boundaries. **Stay out.**
- Beginners trade **with the trend only**. Buy at the start of an impulsive move after a pullback, not at the top of a move.
- If the bigger time frame is at a strong level against your trade, skip the trade.
- The bot only trades in the direction the **daily** chart is trending (tested on 4 years of GBP/USD: trades against or without a daily trend lost money).

## 2. The levels
- Support and resistance come from previous swing points. Old resistance that breaks becomes support, and the reverse.
- In trends, the **21 moving average** (and 8 MA) acts as dynamic support/resistance.
- The **50% and 61.8% Fibonacci** retracement of the last impulse move are strong pullback zones.
- Trend lines need at least 2 clear swing points; draw them on 4H or daily.
- More confluence (several of these in the same place) = higher probability. One or two factors plus a good signal is enough.

## 3. The signals
- **Pin bar:** long tail (about 2/3 of the candle), small body. Bullish pin = long lower tail at support. Bearish pin = long upper tail at resistance. Longer tail = stronger.
- **Engulfing bar:** second body fully covers the first body, opposite colour, at a key level, with the trend.
- **Inside bar:** small candle inside the previous (mother) candle. Trade the breakout of the mother bar in the trend direction; stop beyond the other side of the mother bar.
- **Inside bar false breakout:** price breaks out of the mother bar then closes back inside it (a stop hunt). Trade the reversal at a key level.
- Ignore signals against the trend, signals in the middle of nowhere, and signals in choppy markets.

## Second setup: supply and demand (added by Daniel)
- When the book has no candle signal, a **fresh 1H demand zone** (buys) or **supply zone** (sells) in the trend direction is a setup on its own.
- Zone = a small-bodied 1H base candle followed by a strong move away (more than 1.5 x the 1H ATR within two candles). Fresh = price came back to it at most once before.
- Enter when price reaches the zone; stop beyond the far side of the zone; target and 2:1 rule as below.

## Entries, stops and targets
- Aggressive entry: enter at the close of the signal candle. Conservative entry: wait for a 50% retrace of the signal candle (better price, may be missed).
- Stop loss: beyond the signal candle's tail (below for buys, above for sells).
- Take profit: the next support (for sells) or resistance (for buys).
- **Only take trades with at least 2:1 reward to risk.**

## Money management
- Daniel's limits (his choice, Dec 2026): risk **at most $40 per trade** and **at most $100 a day** in total.
  The book itself suggests 1% of the account per trade (never more than 2%).
- Size the trade by the stop distance, not by feeling.
- Expect losing streaks. A loss does not mean the analysis was wrong.

## Daniel's setup
- Pair: GBP/USD. Analysis: 4H (with daily/weekly for context). Entries: 15 minute chart.
- Risk: at most $40 per trade, $100 a day (set in .env as RISK_PER_TRADE_USD and DAILY_RISK_USD).
  On GBP/USD 1 pip = $10 per 1.00 lot, so lots = $ risk / (stop pips x $10). Example: a 20-pip stop
  with $40 = 0.20 lot. Once a day's signals have risked $100, signals still show (only if every rule
  above is met) but carry a warning that the daily limit is used.
- Avoid opening trades in the hour before, or 30 minutes after, high-impact GBP or USD news.
