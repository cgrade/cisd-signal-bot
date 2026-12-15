# CISD Signal Bot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Python package that turns M15 forex bars into CISD-confirmation signals, backtests them, and sends live signals to Telegram from GitHub Actions.

**Architecture:** Pure functions per concept (candles → swings/bias → key levels → CISD watch) feed one engine that walks CISD-timeframe bars in time order and only reads facts whose `known_at` is not after the current bar. A separate simulator turns signals into trades on M15 bars.

**Tech Stack:** Python 3.11+, pandas, numpy, pytest, dukascopy-python (data), matplotlib (equity chart). GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-15-cisd-signal-bot-design.md`

## Global Constraints

- Python ≥ 3.11; dependencies limited to pandas, numpy, dukascopy-python, matplotlib, pytest.
- All timestamps UTC, tz-aware. Candle index = open time; column `close_time` = when it is known.
- Day/H4 boundaries 17:00 America/New_York; week starts Sunday 17:00 New York.
- Defaults: swing 1/1, `fvg_types=("perfect",)`, rejection ratio 0.25, `cisd_trigger="high"`, `cisd_max_bars=16`, `min_rr=3.0`, `sl_buffer_pips=1.0`, risk 1%.
- No network calls in tests.

## Review Focus

- Look-ahead: a level, swing or bias used before its `known_at` → test truncated vs full data gives identical earlier signals.
- Data gaps / weekends / DST change days → resample tests across March and November DST switches.
- Stop and target in the same candle → must be a loss.
- No swing high above price (no target) → setup skipped with reason, not a crash.
- Sell side mirrors buy side → every detector test has a sell twin.

---

### Task 1: Candles (`cisdbot/data.py`, `cisdbot/config.py`)
**Produces:** `resample_ohlc(df, tf) -> DataFrame[open,high,low,close,close_time]`, `load_csv(path)`, `fetch_dukascopy(symbol, start, end)`, `Settings`, `PROFILES`, `INSTRUMENTS`.
- [ ] Tests: H4 bar opens at 17:00 NY in winter (22:00 UTC) and summer (21:00 UTC); weekly bar opens Sunday 17:00 NY; `close_time` = next boundary.
- [ ] Implement, run `pytest tests/test_data.py`, commit.

### Task 2: Structure (`cisdbot/structure.py`)
**Produces:** `find_swings(df, left, right) -> list[Swing]` (fields `i, time, price, kind, known_at, term`), `structure_bias(df, swings) -> (bias: np.ndarray[int], breaks: list[Break])`, `dealing_range(...)`.
- [ ] Tests: 3-candle swing high/low; intermediate term; body close flips bias, wick does not; sell mirror.
- [ ] Implement, run, commit.

### Task 3: Key levels (`cisdbot/levels.py`)
**Produces:** `KeyLevel` (`kind, direction, bottom, top, start_time, known_at, meta`), `find_fvgs(df, rejection_ratio)`, `find_order_blocks(df, breaks)`, `swing_levels(swings)`.
- [ ] Tests: perfect / rejection / breakaway classification; no FVG if C2 doesn't close beyond C1; bearish mirror; OB = last opposite candle before BOS.
- [ ] Implement, run, commit.

### Task 4: CISD watch (`cisdbot/cisd.py`)
**Produces:** `watch_cisd(o,h,l,c, start, direction, level_bottom, level_top, swing_highs_after, settings) -> CisdResult | None` with `confirm_idx, extreme, extreme_idx, lsc_idx, reason`.
- [ ] Tests: down-close LSC then close above its high confirms; close below level bottom cancels; expiry; sub-structure break confirms; sell mirror.
- [ ] Implement, run, commit.

### Task 5: Engine (`cisdbot/engine.py`)
**Produces:** `generate_signals(base, profile, settings) -> (list[Signal], list[Rejected])`; `Signal` fields `profile, direction, time, entry_type, entry, sl, tp, rr, level_kind, level_bottom, level_top, expiry`.
- [ ] Tests: no-look-ahead (truncated == full prefix) on synthetic data; RR ≥ min_rr for every signal; skip reasons logged.
- [ ] Implement, run, commit.

### Task 6: Backtest (`cisdbot/backtest.py`)
**Produces:** `simulate(signals, base, settings, spread) -> DataFrame trades`, `summarize(trades) -> dict`.
- [ ] Tests: market fill at next open + spread; limit fill/expiry/cancel on target; same-candle SL+TP = loss; busy skip.
- [ ] Implement, run, commit.

### Task 7: CLI, Telegram, CI (`cisdbot/cli.py`, `cisdbot/notify.py`, `.github/workflows/*`, README)
- [ ] `python -m cisdbot synth|download|backtest|signals`; Telegram via urllib; tests workflow; signals workflow (manual trigger).
- [ ] Smoke-run backtest on synthetic data; commit.
