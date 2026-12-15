# CISD Signal Bot — Design

Date: 2026-12-15. Status: approved in conversation ("if it were my call" design), entry rule chosen by Claude (see Decisions).

## Intent

A forex signal bot the owner will eventually trade real money with. One entry model only: the
**CISD confirmation entry** taught by Techriz, using key levels (FVG, order block, swing high/low)
on a higher timeframe and a confirmation on the matching lower timeframe. Order of work:
build → backtest on years of data → forward-test (demo) → only then consider real money.
It must run in the cloud from a GitHub repository, not on the owner's MacBook.

## Goals

- Deterministic, testable rules; no look-ahead in backtests.
- Free data only: Dukascopy (history + recent bars, no API key). MT5/OANDA adapters later.
- Signals delivered by Telegram (free bot API) from GitHub Actions.
- Every rule that the sources leave open is a named setting, so it can be backtested both ways.

## Non-goals (v1)

- Placing broker orders. (MT5's Python package is Windows-only, so it can't run on a Linux cloud box
  or a Mac; OANDA practice API is the likely route later.)
- The other four entry models of the original spec (Fifth Rule, Three-Break, IH&S, Engineered Liquidity).
- Break-even / partial-profit management.

## Anti-goals

- A backtest that peeks at future bars (looks great, fails live).
- Claims of profitability without out-of-sample data.

## Sources and how they map to rules

Transcripts saved in `docs/research/` (YouTube auto-captions; may contain wording errors).

| Rule | Source |
|---|---|
| Key levels are references, never limit orders by themselves | Techriz |
| Key level types: FVG, order block, old highs/lows | Techriz, owner |
| Liquidity-seeking candle (LSC) = candle that stabs into the key level | Techriz |
| Confirmation = candle body closes beyond the LSC (may take several candles), or a sub-structure break inside the level | Techriz |
| Stop beyond the extreme of the reaction (sweep wick) | Techriz, owner |
| Entry at CISD close, or refined into the small OB/FVG inside the confirmation leg, whichever gives ≥ 1:3 | Techriz |
| Target = draw on liquidity (unmitigated swing point on the left) | Techriz, Arjo |
| Swing high = 3-candle pattern: middle high above both neighbours' highs (wicks) | Arjo |
| Swing/FVG is mitigated the first time price trades into it | Arjo |
| FVG: C2 must close beyond C1's extreme; class by C3: rejection (worst), perfect/consolidation (best), breakaway (C3 closes beyond C2) | Arjo |
| Bias = HTF structure (body-close breaks), premium/discount 50% | Original spec, Techriz |

## Timeframe profiles

| Profile | Key-level TF | CISD TF | Bias TF (must agree with key-level TF) |
|---|---|---|---|
| H4 | H4 | M15 | D1 |
| D1 | D1 | H1 | W1 |
| W1 | W1 | H4 | W1 |

Candles are built from M15 data on the forex day: day and H4 boundaries at 17:00 New York time,
week starts Sunday 17:00 New York (handles daylight saving).

## The rules (buy side; sell side is the mirror)

1. **Bias.** On a timeframe, walk bars in order. The most recent confirmed swing high/low are the
   break levels. A candle *body close* above the swing high → bullish; below the swing low → bearish.
   Wicks alone never change bias. Bias for a profile = key-TF bias, and (setting
   `require_bias_agreement`, default on) the bias TF must agree.
2. **Key levels (bullish, for buys)** — known only once the last candle forming them has closed:
   - FVG: C2 closes above C1 high and C3 low > C1 high; zone [C1 high, C3 low]. Class:
     breakaway if C3 closes above C2 high; rejection if gap ÷ potential gap (C2 high − C1 high) < 0.25;
     otherwise perfect. Default traded classes: perfect only (Arjo's advice), setting `fvg_types`.
   - Order block: last down-close candle before the candle whose body close breaks the latest swing
     high (bullish BOS); zone = that candle's low–high.
   - Swing low: confirmed swing low; zone = its low price.
3. **Premium/discount** (default on): dealing range = latest confirmed key-TF swing low to the highest
   high since it. Buy levels must sit at or below 50% (zone midpoint ≤ equilibrium).
4. **Tap.** The first CISD-TF candle after a level is known that trades into it is the tap; that also
   mitigates the level (it can't be used again). Priority when several are tapped at once: FVG > OB > swing.
5. **CISD watch** starting at the tapping candle (the first LSC):
   - Track the sweep extreme (lowest low since the tap).
   - When a new extreme is made, the LSC becomes that candle if it closed down, else the most recent
     down-close candle in the watch, else that candle.
   - **Confirmed** when a candle body closes above the LSC trigger (`cisd_trigger`: `high` default, or `open`),
     or (setting `use_substructure_break`, default on) above the most recent CISD-TF swing high formed
     after the tap.
   - **Cancelled** if a candle closes below the level's bottom (a run through it, not a sweep), or after
     `cisd_max_bars` (16) candles.
6. **Trade levels.** Stop = sweep extreme − `sl_buffer_pips` (1 pip). Target = nearest key-TF swing high
   above price that is known and not yet traded through. No target → no trade.
7. **Entry (Decision: Techriz's rule).** Market at the next candle's open if risk:reward ≥ 3 after spread.
   Otherwise try a refined limit: an FVG formed inside the confirmation leg (its top) or the LSC's open,
   the highest one that gives ≥ 3R; limit expires after 16 CISD-TF candles or if target is hit first.
   Otherwise skip and log the reason.
8. **Optional session filter** (`sessions`, default off): only confirmations whose close time is inside
   the given UTC hour windows.

## Backtest rules

- Simulated on M15 bars (bid prices, as Dukascopy provides). Buys pay the spread on entry; sells pay it on exit.
- One position or pending order at a time per symbol; later signals are logged as skipped.
- If stop and target are both inside one M15 candle → counted as a loss (conservative).
- Risk 1% of equity per trade, compounding. Report: trades, win rate, average R, total R, profit factor,
  max drawdown, per-year breakdown, and the trade list CSV.
- A test proves no look-ahead: signals from truncated data equal those from full data up to the cut.

## Deployment

- GitHub repository; GitHub Actions runs tests on every push.
- A second workflow (manual trigger now; schedule commented out until backtests justify it) downloads
  recent Dukascopy bars, runs the engine, and sends any signal confirmed on the latest closed candle to
  Telegram (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` repository secrets).
- Caveats to verify: GitHub's free minutes for private repos and scheduled-run delays; Dukascopy's
  free chart feed is not an official API and may change.

## Decisions made by Claude (owner can change)

- Entry: whichever of CISD close / refined entry gives ≥ 1:3 (the owner did not pick; this is Techriz's method).
- Swing size 1 candle each side (Arjo), not the 2 first proposed.
- Target = nearest unmitigated key-TF swing (`target_term: short`); `intermediate` available.
- The original spec's "invalid FVG" overlap rule was dropped: it can never trigger.
- Fixed 10-pip stop buffer from the original spec replaced by 1 pip beyond the wick (setting).

## Left to the builder

Code layout, data formats, CLI shape, test fixtures.
