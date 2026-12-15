# CRT bias, fixed 3R target, hourly live run and web dashboard — design

Date: 2026-12-15. Builds on `2026-12-15-cisd-signal-bot-design.md`.

## Why

The owner wants to front-test the CISD bot live: see every signal, including setups still
forming, on a hosted web page, updated automatically, before risking money. They also want
Candle Range Theory (CRT) to set the direction, and every trade to aim for exactly 3R.

## The owner's rules (as stated)

1. **CRT decides bias/direction.** Uses H4, D1 and W1 candles — never monthly. When price sweeps
   a candle's high, it is expected to go on to take that candle's low (and the reverse).
2. **Take-profit is exactly 3R.** Close the trade at 3R; do not hold for more.
3. **No 3R, no trade.** If a setup can't reach 3R, skip it.
4. **Hourly check** by a GitHub workflow.
5. **Hosted, live UI on Vercel** listing all signals, including ones that are forming.
6. **Clearer charts**, especially the higher-timeframe view.

Everything else here is Claude's call and is marked so.

## Approaches considered for the live part

| Approach | Trade-off |
|---|---|
| **A. Static page on Vercel; GitHub job writes JSON to the `results` branch; page reads it from GitHub (picked)** | No server, no keys, no redeploys. The page is never more out of date than the last job run. |
| B. Python serverless function on Vercel computes signals per page view | Duplicates the GitHub job, hits Dukascopy on each view, risks function time limits. |
| C. GitHub job commits JSON to `main`, triggering a Vercel redeploy every hour | 24 commits and deploys a day, noisy history. |

The owner handed over the how (GitHub + Vercel); Claude picked A.

## Strategy changes

### CRT model (new module `cisdbot/crt.py`) — revised after the owner asked for CRT to be studied

The CRT model replaces the separate bias step. It is the strategy's entry model.
Research and sources: `docs/research/crt-notes.md`.

**Profiles** (owner's pairing; CRT, key levels and entry all on the same pair of timeframes):

| Profile | CRT candles and key levels | Entry |
|---|---|---|
| H4 | 4-hour | 15-minute |
| D1 | daily | 1-hour |
| W1 | weekly | 4-hour |

**Rules for a sell** (a buy mirrors it):

1. **Range candle (C1):** the last closed CRT-timeframe candle.
2. **Tap:** C2 (the current candle) trades above C1's high and into a fresh bearish key level on
   the CRT timeframe: an FVG, an order block, or a swing high. "Fresh" means not traded into
   before C2 began.
3. **Confirmation:** the existing CISD on the entry timeframe.
4. **Cancelled if** C2 closes above C1's high before the CISD, or price closes above the key
   level's top.

**Direction:** the side that was swept sets the direction.

**Settings the backtest compares** (Claude's call, so the owner can choose with numbers):

| Setting | Default | Alternative |
|---|---|---|
| `crt_require_key_level` | `true` | `false`: any sweep of C1 counts |
| `bias_mode` | `crt` | `structure_too`: market-structure bias must also agree |

The previous model (key-level tap with structure bias) stays available as `model=classic`, for
comparison only.

### Fixed 3R target

- **Stop and TP:** the stop is unchanged (CISD sweep extreme ± buffer). TP is placed so the trade
  makes exactly 3R after spread.
- **Room check:** a trade is taken only if the 3R TP lies at or before the CRT target, i.e. the
  opposite end of C1. (In `classic`, the nearest unmitigated swing is used instead.)
- **Fallback entry:** if the market entry fails the room check, the existing refined-limit entry
  is tried, since its smaller risk gives a closer TP.
- No partials, no breakeven, no trailing.

## Live run (hourly)

`.github/workflows/signals.yml`:

- Runs on cron `5 * * * 0-5`, five minutes after each hour (GitHub may start it late).
- Writes `live/` on the `results` branch:
  - **`live/state.json`:** generated time, and per symbol:
    - last price;
    - structure bias and CRT bias per H4/D1/W1, with the CRT range, target and status;
    - **forming setups**: level tapped, waiting for CISD, including the price a candle must close
      beyond;
    - **signals from the last 30 days**, each with a status: waiting for fill / open / won +3R /
      lost −1R / expired. Status is computed by the existing simulator.
  - **`live/candles/<SYMBOL>_<TF>.json`:** the last ~500 candles per timeframe, for the charts.
- Telegram alerts stay optional and unchanged.
- Symbols: EURUSD, GBPUSD, XAUUSD; profiles H4 and D1 (as now).

## Dashboard (`web/`, static HTML/JS/CSS, no build step) — layout is Claude's call

```
CISD Signal Bot — front test (not trading advice)       updated 14:05 UTC ⟳
┌ EURUSD ───────────┐ ┌ GBPUSD ───────────┐ ┌ XAUUSD ───────────┐
│ W1 ▲ CRT→1.1920   │ │ ...               │ │ ...               │
│ D1 ▼ CRT→1.1710   │
│ H4 ▼ structure    │
└───────────────────┘
FORMING   EURUSD H4 SELL  OB 1.1790–1.1805 tapped 13:00 — needs M15 close < 1.1781
LIVE      GBPUSD D1 BUY   entry 1.3402  SL 1.3371  TP 1.3495 (3R)   open
CLOSED    EURUSD H4 SELL  +3R  …
```

- Clicking a row opens a zoomable candlestick chart with tabs for the higher timeframe (key
  level) and the confirmation timeframe. The chart shows:
  - the level as a shaded box from where it formed;
  - entry/SL/TP lines;
  - the CRT range candle's high/low;
  - only the swings that matter.
- Charts use TradingView's open-source Lightweight Charts library (Apache-2.0). Its current API
  will be verified before use.
- The page auto-refreshes every 5 minutes and shows a warning when data is older than 2 hours.
- Public, read-only, no login.
- Hosted as a Vercel project linked to the GitHub repo, root `web/`, on the free `*.vercel.app`
  address. It redeploys on pushes to `main`; live data needs no redeploy.

## Backtest charts

The PNGs are made clearer:

- One timeframe per image row, larger.
- Higher-timeframe view limited to ~40 candles.
- Only intermediate-term swings marked.
- The key level drawn as a box from where it formed.
- The CRT range candle highlighted.
- A short text legend on the image.

## Order of work

1. CRT module + 3R target + `bias_mode`, test-first.
2. Rerun the backtest on GitHub for each `bias_mode`. Tune only on 2019–2023; judge on
   2024–2026.
3. Live state JSON + hourly workflow.
4. Dashboard + Vercel project.
5. Clearer backtest charts.

## Non-goals

- No broker connection or automatic trading.
- No monthly CRT.
- No logins or user accounts.
- No paid services or API keys.

## Risks the owner should know

- **Late signals:** an hourly check reports an M15 confirmation up to ~1 hour late. Price may have
  moved by then.
- **Data feed:** Dukascopy's free feed is unofficial and its delay is unknown.
- **Free tiers:** GitHub and Vercel free-tier terms may have changed; check them.
- **Not yet profitable:** the strategy has not yet shown a profit in backtests (run 2: −29.9R).
