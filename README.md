# CISD Signal Bot

A forex signal bot built on **Candle Range Theory (CRT) + the CISD confirmation entry**. On the
4-hour, daily and weekly charts it treats the last closed candle (C1) as a range. When the next
candle sweeps C1's high or low into a fresh key level (fair value gap, order block or swing point),
it drops to the paired lower timeframe and waits for the CISD close. Then it gives a signal: entry,
a stop beyond the sweep, and a take-profit of **exactly 3R**. If 3R doesn't fit inside C1's range,
there's no trade.

A live dashboard (hosted on Vercel, data refreshed hourly by GitHub Actions) shows every signal,
including setups that are still forming.

> **Status: front-testing tool. Not proven profitable.** Backtest on years of real data, then demo-trade it,
> before risking money. Nothing here is financial advice.

## How it decides (short version)

| Step | Rule |
|---|---|
| Range (C1) | The last closed candle on the CRT timeframe. Its high and low are the liquidity. |
| Sweep (C2) | The next candle trades beyond C1's high (sell idea) or low (buy idea) **and into a fresh key level** of the same direction on that timeframe. |
| Key levels | Higher-timeframe **reference areas** (no orders are ever placed on them): FVG (only "perfect" FVGs by default), order block (last opposite candle before a break), Morning Star order block (source candle → a candle clears its low/high → a candle closes beyond its open), old swing high/low. Priority when they overlap: FVG, then OB, then old high/low. |
| Valid key level | Fresh (not traded into since it formed = unmitigated), and on the right side of the 50% line of the swing dealing range: premium for sells, discount for buys. Allowed when no range is known yet. |
| CISD | On the lower timeframe, a candle body closes beyond the candle that dug in (the liquidity-seeking candle), or beyond the small swing inside the move. |
| Cancelled | C2 closes beyond the swept side before the CISD (a breakout, not a sweep), or price closes through an FVG/OB, or no CISD within 16 candles. |
| Stop | Beyond the sweep wick, plus 1 pip. |
| Take-profit | Exactly **3R** after spread, and only if it lies inside C1's range (the CRT target is the opposite end of C1). |
| Entry (POI) | The entry always sits on a lower-timeframe **POI**: the CISD block (the candle that dug in, from its open to the sweep: a minor order block) or an unmitigated entry-timeframe FVG in the move. Market at the CISD close if 3R fits; otherwise a limit on the POI edge price reaches first, if 3R fits from there; otherwise no trade. |

| Profile | CRT candles + key levels | Entry (CISD) |
|---|---|---|
| H4 | 4-hour | 15-minute |
| D1 | daily | 1-hour |
| W1 | weekly | 4-hour |

Design and sources: `docs/superpowers/specs/2026-12-15-crt-3r-live-dashboard-design.md`,
`docs/superpowers/specs/2026-12-15-keylevel-poi-dashboard-design.md`, `docs/research/crt-notes.md` (CRT),
`docs/research/techriz-keylevels-notes.md` (key level vs POI, order blocks) and the other transcripts in
`docs/research/` (Techriz, Arjo).
Every open choice is a setting in `cisdbot/config.py`. The earlier model (key-level tap with
market-structure bias) is still available for comparison with `--set model=classic`.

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
python -m cisdbot backtest --data data/EURUSD_M15.csv --profiles H4 --set bias_mode=structure_too
python -m cisdbot backtest --data data/EURUSD_M15.csv --profiles H4 --set crt_require_key_level=false

# 3. Live snapshot for the dashboard (downloads recent data; prints new signals)
python -m cisdbot live --out live --dry-run
# view it: cd web && python3 -m http.server, then open http://localhost:8000/?data=<folder served with CORS>
```

Backtest output folder: `summary.json` (win rate, average R, profit factor, drawdown, per year),
`trades.csv` (every trade), `rejected.csv` (every setup skipped and why), `equity.png`,
and with `--charts 24` a `charts/` folder: one picture per sample trade. Top: the CRT range candle and
key level. Bottom: the tap, the candle that dug in, the CISD close, entry, stop, take-profit and exit,
plus a plain-English summary, so you can check the bot reads setups the way you would.

## Run it in the cloud (GitHub)

1. Push this folder to a GitHub repository.
2. **Tests** run automatically on every push (`.github/workflows/tests.yml`).
3. **Backtests:** Actions tab → *backtest* → *Run workflow*. Pick symbol, dates, profiles. Results,
   including charts of 24 sample trades, are published to the `results` branch: open
   `https://github.com/<you>/<repo>/tree/results` and click the run's folder → `charts`.
4. **Live data (hourly):** `.github/workflows/live.yml` runs 5 minutes past every hour, Sunday–Friday
   (UTC). It runs EURUSD, GBPUSD and XAUUSD on all three profiles and publishes `state.json` and
   candle files to the `live` branch, replacing it each time so it never grows. Run it once by hand
   from the Actions tab (*live* → *Run workflow*) so the dashboard has data straight away.
5. **Dashboard:** the static site in `web/` is deployed by Vercel (project root `web`). It reads the
   `live` branch directly from GitHub, so it doesn't need re-deploying when data changes. One screen:
   - a market strip: price, structure on 4H/daily/weekly, and which side of each CRT range is swept;
   - a setup list with **Forming** / **Live** / **Closed** tabs and a market filter;
   - a large chart of the selected setup on its key timeframe or its entry timeframe. The key level
     is the amber band (reference only), the POI the blue band (where an order may sit), C1 the grey
     box, plus entry, stop, take-profit and the 50% line;
   - "Why this setup": a checklist (CRT sweep, key level, premium/discount, CISD, 3R fits), and the
     trade card (entry, POI, stop, target, risk in pips, status, result).
6. **Telegram alerts (optional):**
   - In Telegram, message `@BotFather`, send `/newbot`, and copy the token.
   - Send your new bot a message, then open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy `chat.id`.
   - In GitHub: Settings → Secrets and variables → Actions → add `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`.
   - The hourly job then sends each new signal once.

Things to know about GitHub Actions (check GitHub's current docs; these change):
- Scheduled runs can start late.
- In public repositories, GitHub pauses scheduled workflows after 60 days without repository
  activity. Re-enable them from the Actions tab.
- An hourly check reports a 15-minute confirmation up to about an hour late, so price may have
  moved by the time you see it. The dashboard shows when each signal was confirmed.

## Backtest on your MT5 broker's data

Use this to test the bot on the exact prices and spreads your own broker shows you.

**1. Export from MetaTrader 5** (menu names are from MT5's desktop app; your version may differ slightly):
1. Open **View → Symbols** (Ctrl+U) and go to the **Bars** tab.
2. Pick the symbol (e.g. EURUSD), timeframe **M15** (M1 or M5 also work; H1 and above are refused),
   and the widest date range your broker allows. Click **Request**.
3. Click **Export Bars** and save the file, e.g. `EURUSD_M15.csv`.

How far back the data goes depends on your broker. If you get less history than you asked for, your
broker may not keep more M15 data; check the first date in the file.

**2. Upload it to GitHub:** in the repo, open the `data/mt5` folder → **Add file → Upload files**.
GitHub's website limits uploads to about 25 MB per file (check GitHub's docs; limits change). An 8-year M15
file is usually smaller than that; if yours is bigger, zip it and upload the `.zip` instead.

**3. Run it:** Actions → *backtest* → *Run workflow*. Set `data_file` to e.g. `data/mt5/EURUSD_M15.csv`,
and `symbol` to match. Results go to the `results` branch as `EURUSD-mt5-runN`.

What the importer does:
- **Time zone.** MT5 writes times in your broker's *server* time, not UTC. The bot works out the server
  clock from the weekly open (the market opens Sunday 17:00 New York). It knows "New York close" servers
  (UTC+2 in winter, UTC+3 in summer: `ny+7`) and fixed offsets (`utc+0` … `utc+3`). If it can't tell, the
  run stops and asks you to set `server_tz` yourself. Your broker's website or support can tell you its
  server time zone.
- **Spread.** MT5 records a spread (in points) for every bar. The backtest charges that recorded spread on
  every entry and exit instead of a flat 1 pip. On a raw-spread account with a commission, add the
  commission with `--commission-pips` on the command line (for example 0.7 for about $7 per round lot on EURUSD;
  use your broker's real figure).
- **Prices.** MT5 bars are Bid prices, the same as the Dukascopy data, so the rest of the bot is unchanged.

On your Mac: `python -m cisdbot backtest --data ~/Downloads/EURUSD_M15.csv --profiles H4 D1 W1 --charts 24`.

## Data sources

| Use | Source | Cost | Notes |
|---|---|---|---|
| History + recent bars | Dukascopy via `dukascopy-python` | Free, no key | Unofficial public chart feed; could change. Bid prices; spread is added in the backtest. |
| Your own data | Any CSV (`time,open,high,low,close`, UTC) or an MT5 bar export | — | MT5 server time is converted to UTC and the recorded spread is used. See the section above. |
| Broker orders (later) | OANDA v20 practice API, or MT5 | Free demo | MT5's Python package is Windows-only, so it won't run on GitHub's Linux machines or a Mac. |

## Honest limits

- Rules come from YouTube teaching (auto-generated captions) turned into code. Some judgement calls
  were needed; they are listed in the design doc under "Decisions made by Claude".
- Synthetic data in `cisdbot synth` is a random walk for testing the plumbing only. Its results mean nothing.
- Dukascopy backtests use a fixed spread; MT5 backtests use the broker's recorded spread per bar. Neither
  models slippage beyond candle gaps, so real fills will be worse.
- One position at a time per run; no break-even or partial profits yet.
