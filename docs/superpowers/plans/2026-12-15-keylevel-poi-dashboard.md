# Key level vs POI + Dashboard Rebuild Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the CRT engine treat HTF key levels as reference areas with validity filters and a Morning Star OB type, record the LTF POI every entry uses, and replace the dashboard with a single-screen chart-first UI.

**Architecture:**
- **Python package `cisdbot`:**
  - `levels.py` gains a detector.
  - `engine.py` gains a premium/discount filter and POI fields on `Signal`.
  - `live.py` adds POI and checklist data to `state.json`.
- **Static `web/`:** reads `state.json` and draws bands with a Lightweight Charts series primitive.

**Tech Stack:** Python 3.12, pandas, numpy, pytest; vanilla JS and TradingView Lightweight Charts 5.4 (vendored).

**Spec:** `docs/superpowers/specs/2026-12-15-keylevel-poi-dashboard-design.md`

## Global Constraints

- Take-profit is exactly `tp_r` = 3R after spread; no 3R room → no trade (`no_room_for_3r`).
- Limit entries only at a POI edge (`cisd_ob` or `ltf_fvg`); never at an HTF key level.
- Timeframe pairs unchanged: H4→15min, D1→1h, W1→4h.
- No look-ahead: every fact is used only once its `known_at` is not later than the bar examined.
- No new dependencies, no paid services.
- Every rejection reason keeps the existing snake_case style.

## Review Focus

- **No dealing range known yet** (start of the data) → the level is allowed, not rejected.
- **Morning Star with no sweep of the source low before the engulf** → not a Morning Star.
- **A forming setup whose LSC is the tap bar itself** → `poi_top`/`poi_bottom` are still finite numbers.
- **The dashboard with zero setups, or a symbol with `error: "no data"`** → it renders an empty state
  without JS errors.
- **A signal whose `poi_*` fields are null** (old snapshots) → the chart still draws, just without the
  POI band.

---

### Task 1: Morning Star order block detector

**Files:**
- Modify: `cisdbot/levels.py`, `cisdbot/config.py`, `cisdbot/engine.py` (`_prepare`)
- Test: `tests/test_levels.py`

**Interfaces:**
- Produces: `find_morning_star_obs(df: pd.DataFrame, max_span: int = 4) -> list[KeyLevel]`
  - kind `"ms_ob"`, `meta = {"i": source_i, "engulf_i": e, "entry_ref": open[i]}`.
  - `PRIORITY["ms_ob"] = 1`.
- Produces: `Settings.use_morning_star: bool = True`.

- [ ] **Step 1: Write failing tests.**
  - `test_morning_star_bullish`: candles source (o=1.10, c=1.09, l=1.088), clear (l=1.085, c=1.092),
    engulf (c=1.105). Expect one level with direction 1, bottom 1.085, top 1.10, `known_at` = engulf
    close_time.
  - `test_morning_star_needs_sweep`: the same, but no candle trades below the source low → no level.
  - `test_morning_star_bearish_mirror`.
- [ ] **Step 2:** Run `pytest tests/test_levels.py -q`. Expect FAIL (ImportError).
- [ ] **Step 3: Implement the detector.**
  - Source `i` is down-close (buys).
  - Engulf `e` is the first candle in `i+1..i+max_span` with close > open[i].
  - It requires min(low[i+1..e]) < low[i].
  - Zone [min low i..e, open[i]].
  - Mirror for sells.
  - Wire into `_prepare` when `s.use_morning_star`.
- [ ] **Step 4:** Run `pytest -q`. Expect all pass.
- [ ] **Step 5:** Commit "Morning Star order block key level".

### Task 2: Premium/discount filter and POI fields in the CRT engine

**Files:**
- Modify: `cisdbot/engine.py`, `cisdbot/config.py`
- Test: `tests/test_crt.py`

**Interfaces:**
- Produces: `Settings.crt_premium_discount: bool = True`.
- Produces: `Signal` gains `poi_kind: str | None`, `poi_top: float | None`, `poi_bottom: float | None`,
  `eq: float | None`.
- Produces: the open_watch dict gains `poi_top`, `poi_bottom` (LSC open ↔ sweep extreme) and `eq`.
- Produces: rejection reasons `not_in_premium` / `not_in_discount`.

- [ ] **Step 1: Write failing tests.**
  - `test_market_signal_has_cisd_ob_poi`: the existing market-sell fixture. `poi_kind == "cisd_ob"`;
    `poi_bottom <= entry <= poi_top` is not required, but `poi_top` = the LSC open and `poi_bottom` =
    the sweep extreme ordering, with `min < max`.
  - `test_limit_signal_poi_matches_entry`: the refined-limit fixture. The entry equals `poi_top`
    (sells: `poi_bottom`) or the FVG proximal edge, and `poi_kind in {"cisd_ob", "ltf_fvg"}`.
  - `test_premium_filter_rejects`: monkeypatch `cisdbot.engine.dealing_range` to return a range whose
    eq is above the level mid. Expect the sell to be rejected with `not_in_premium`.
  - `test_no_dealing_range_allows`: patch it to return None. The signal is still produced.
- [ ] **Step 2:** Run the tests. Expect FAIL.
- [ ] **Step 3: Implement.**
  - In `_crt`, after the bias check, when the setting is on and `lv` is not None:
    - compute `rng = dealing_range(htf, ctx.htf_swings, d, upto, known_by=t_open)`;
    - `upto` = the last HTF candle closed by `t_open`.
  - If `rng` exists and the level mid is on the wrong side of eq → reject. Pass `eq` into `_plan_trade`
    through `extra`.
  - In `_plan_trade`, set the POI:
    - market → `cisd_ob` with the LSC open and the sweep;
    - FVG limit → `ltf_fvg` with the FVG bottom/top;
    - LSC-open limit → `cisd_ob`.
- [ ] **Step 4:** Run `pytest -q`. Expect all pass (existing tests unchanged).
- [ ] **Step 5:** Commit "Premium/discount for CRT key levels; record the POI of every entry".

### Task 3: Snapshot data for the new dashboard

**Files:**
- Modify: `cisdbot/live.py`
- Test: `tests/test_live.py`

**Interfaces:**
- Consumes: the Task 2 Signal fields and the open_watch keys.
- Produces:
  - Signal rows gain `level_type`, `poi_kind`, `poi_top`, `poi_bottom`, `eq`, `key_tf`, `entry_tf`,
    `checks`.
  - Forming rows gain `poi_top`, `poi_bottom`, `eq`, `key_tf`, `entry_tf`, `checks`.
  - `checks` is a list of `{"label": str, "ok": bool | None}`, in this order:
    CRT sweep, key level tapped, premium/discount, CISD close, 3R fits.
  - For forming rows the last two are `None`.
  - When `eq` is None, premium/discount is `ok: None` with label "premium/discount (no range yet)".
- Produces: `state.json` `settings` adds `crt_premium_discount`.

- [ ] **Step 1: Write failing tests.**
  - `test_signal_row_has_checks`: build a Signal and call `_signal_row`. `checks` has 5 items, all `ok`
    True when `eq` is given; `poi_kind` is passed through.
  - `test_forming_checks_pending`.
- [ ] **Step 2:** Run. Expect FAIL.
- [ ] **Step 3:** Implement `_checks(side, level_kind, key_tf, entry_tf, eq, level_mid, confirmed)` in
  `live.py`.
- [ ] **Step 4:** Run `pytest -q`. Expect pass.
- [ ] **Step 5:** Commit "Snapshot: POI, equilibrium and validity checklist per setup".

### Task 4: Dashboard rebuild

**Files:**
- Rewrite: `web/index.html`, `web/style.css`, `web/app.js`
- Test: a Playwright smoke script in the scratchpad (not committed). It serves a snapshot made by
  `python -m cisdbot live` on synthetic data, then checks for no console errors and takes screenshots
  at 1440×900 and 390×844.

**Interfaces:**
- Consumes: the `state.json` fields from Task 3 and `candles/<SYM>_<tf>.json` (`[t,o,h,l,c]`).
- Produces: `BandPrimitive` (in `app.js`) for `series.attachPrimitive`:
  - `{price top/bottom, from time, to time|null, fill, label}`;
  - draws a filled rectangle in bitmap space.

- [ ] **Step 1: Layout** (per the spec sketch):
  - top market strip;
  - left setup list with filter tabs and counts;
  - right chart header with Key TF / Entry TF toggle;
  - chart;
  - checklist and trade cards;
  - empty states.
- [ ] **Step 2: Chart.**
  - Bands: key level (amber), POI (blue), C1 box (grey).
  - Dotted C1 high/low; entry/SL/TP price lines.
  - Markers: tap, CISD, fill, exit.
  - Visible range fitted around the setup.
- [ ] **Step 3: Smoke test.** Run the Playwright script. Expect no console errors, then look at the
  screenshots.
- [ ] **Step 4:** Commit "Dashboard rebuild: chart-first single screen with key level, POI and checklist".

### Task 5: Docs and real-data check

- [ ] Update the README (key level vs POI, Morning Star, premium/discount, new dashboard).
- [ ] Run the whole suite with `pytest -q`. Expect all pass.
- [ ] Push to `main`. Then check that the Vercel deployment of the new commit is READY.
