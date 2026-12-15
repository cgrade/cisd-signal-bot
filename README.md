# CISD Signal Bot

A forex signal bot built around one entry model: the **CISD confirmation entry** (change in state of
delivery). It marks key levels (fair value gaps, order blocks, swing highs/lows) on a higher timeframe,
waits for price to dig into one in the direction of the bias, then waits for the confirmation on the
matching lower timeframe before giving a signal with entry, stop loss and target.

> **Status: research tool. Not proven profitable.** Backtest on years of real data, then demo-trade it,
> before risking money. Nothing here is financial advice.

## How it decides (short version)

| Step | Rule |
|---|---|
| Bias | Candle **body close** beyond the latest swing high (bullish) or swing low (bearish). Wicks don't count. The bias timeframe must agree. |
| Key levels | FVG (C2 closes beyond C1; only "perfect" FVGs by default), order block (last opposite candle before a break), old swing high/low. Buys only from discount (below 50% of the range), sells only from premium. |
| Tap | First lower-timeframe candle that trades into an untouched key level. |
| CISD | A candle body closes beyond the liquidity-seeking candle (the candle that dug into the level), or beyond the small swing inside the level. Cancelled if price closes through the level. |
| Stop | Beyond the sweep wick, plus 1 pip. |
| Target | Nearest untouched swing high/low on the key-level timeframe (draw on liquidity). |
| Entry | Market if reward:risk ≥ 3 after spread; otherwise a limit at a small FVG / the candle open inside the move, if that gives ≥ 3; otherwise no trade. |

| Profile | Key levels | Confirmation | Bias must agree |
|---|---|---|---|
| H4 | H4 | M15 | D1 |
| D1 | D1 | H1 | W1 |
| W1 | W1 | H4 | W1 |

The full rule set and where each rule comes from: `docs/superpowers/specs/2026-12-15-cisd-signal-bot-design.md`.
Source transcripts (Techriz, Arjo): `docs/research/`. Every open choice is a setting in `cisdbot/config.py`.

## Run it on your Mac

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m pytest -q                                   # all tests should pass

# 1. Download free M15 history (Dukascopy, no API key)
python -m cisdbot download --symbol EURUSD --start 2019-01-01 --end 2026-12-01 --out data/EURUSD_M15.csv

# 2. Backtest
python -m cisdbot backtest --data data/EURUSD_M15.csv --symbol EURUSD --profiles H4 D1 --out results/eurusd

# Try a variation of a rule
python -m cisdbot backtest --data data/EURUSD_M15.csv --profiles H4 --set cisd_trigger=open min_rr=2.5

# 3. Check for live signals (prints; sends to Telegram if configured)
python -m cisdbot signals --symbols EURUSD --profiles H4 --dry-run
```

Backtest output folder: `summary.json` (win rate, average R, profit factor, drawdown, per year),
`trades.csv` (every trade), `rejected.csv` (every setup skipped and why), `equity.png`,
and with `--charts 24` a `charts/` folder: one picture per sample trade showing the key level, bias,
tap, liquidity-seeking candle, sweep, CISD close, entry, stop and target, so you can check the bot
reads setups the way you would.

## Run it in the cloud (GitHub)

1. Push this folder to a GitHub repository.
2. **Tests** run automatically on every push (`.github/workflows/tests.yml`).
3. **Backtests:** Actions tab → *backtest* → *Run workflow*. Pick symbol, dates, profiles. Results,
   including charts of 24 sample trades, are published to the `results` branch: open
   `https://github.com/<you>/<repo>/tree/results` and click the run's folder → `charts`.
4. **Telegram signals:**
   - In Telegram, message `@BotFather`, send `/newbot`, and copy the token.
   - Send your new bot a message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
   - In GitHub: Settings → Secrets and variables → Actions → add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
   - Actions tab → *signals* → *Run workflow* to test. When you're ready, uncomment the `schedule:` lines in
     `.github/workflows/signals.yml` to check every 15 minutes.

Things to know about GitHub Actions (check GitHub's current docs; these change):
scheduled runs can start late; private repositories get a limited number of free minutes per month
(a 15-minute schedule uses a lot of them; public repositories are treated differently).

## Data sources

| Use | Source | Cost | Notes |
|---|---|---|---|
| History + recent bars | Dukascopy via `dukascopy-python` | Free, no key | Unofficial public chart feed; could change. Bid prices; spread is added in the backtest. |
| Your own data | Any CSV (`time,open,high,low,close`) or MT5 export | — | MT5 exports are in broker server time; convert to UTC first. |
| Broker orders (later) | OANDA v20 practice API, or MT5 | Free demo | MT5's Python package is Windows-only, so it won't run on GitHub's Linux machines or a Mac. |

## Honest limits

- Rules come from YouTube teaching (auto-generated captions) turned into code. Some judgement calls
  were needed; they are listed in the design doc under "Decisions made by Claude".
- Synthetic data in `cisdbot synth` is a random walk for testing the plumbing only. Its results mean nothing.
- Backtests assume a fixed spread and no slippage beyond candle gaps; real fills will be worse.
- One position at a time per run; no break-even or partial profits yet.
