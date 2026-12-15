# Key level vs POI strategy update + dashboard rebuild (design)

Approved by the owner on 2026-12-15 ("approve it, build both the strategy and the dashboard").
Research: `docs/research/techriz-keylevels-notes.md`.

## Intent

- **Strategy:** the bot should follow Techriz's separation of the two terms.
  - **Key level:** a higher-timeframe reference area. Confirmation only; never a limit order.
  - **POI:** a lower-timeframe point. A limit order is allowed there.
  - **What stays the same:**
    - CRT decides direction.
    - TP is exactly 3R.
    - A setup with no room for 3R is not taken.
- **Dashboard:** the owner disliked the current one. The new one is a single screen built around a
  large chart:
  - The key level and the POI are drawn so they are easy to tell apart.
  - A plain checklist says why the setup is valid.

## Goals

1. **Key-level validity:**
   - premium/discount;
   - unmitigated (already true: a level arms only on its first touch after it forms);
   - priority FVG > OB > old high/low (already the tie-break).
2. **New HTF key-level type:** the Morning Star order block.
3. **Explicit POI on the entry timeframe:**
   - Every signal records which POI its entry uses and that POI's zone:
     - `cisd_ob` = the CISD block, i.e. the liquidity-seeking candle, Techriz's "minor OB";
     - `ltf_fvg` = an unmitigated entry-timeframe FVG in the confirmation leg.
   - **Market entries** happen on the CISD close, and the POI is still recorded.
   - **Limit entries** sit only on a POI edge.
4. **Dashboard:**
   - setup list with Forming / Live / Closed filters;
   - big chart showing the key level band, the POI band, the C1 range, and entry/SL/TP;
   - validity checklist;
   - trade card;
   - market strip.

## Non-goals and anti-goals

- **Not added now:**
  - the "Techriz OB" (inverse pin engulfed);
  - hidden-block detection;
  - session (London) filters;
  - the "kiss of death" daily-close rule.
  These are noted in the research but stay out of scope.
- **Do not change** the 3R rule, the timeframe pairs, the data source, or the hourly job.
- **No paid services.**
- **Anti-goal:** a dashboard that looks busy but does not answer, at a glance, "what is forming, what is
  live, why is it valid, where are entry/SL/TP".

## Decisions (owner-approved unless marked "builder's call")

- **Premium/discount uses the HTF swing dealing range** (builder's call, changed from the proposal).
  - The proposal said "50% of C1's range". But a CRT sell level always lies above C1's high, so that
    test would never reject anything.
  - Instead we use Techriz's own rule: 50% of the swing range after the last structure break. This is
    the existing `dealing_range()` from Arjo's protected swing to the extreme since.
  - **Sells:** the level's midpoint must be ≥ equilibrium. **Buys:** it must be ≤ equilibrium.
  - **No known range:** the level is allowed (builder's call). Rejecting it would starve early data.
  - **Setting:** `crt_premium_discount: bool = True`. Rejection reasons: `not_in_premium` /
    `not_in_discount`.
- **Morning Star OB** (bullish; bearish mirrors), on key timeframes only:
  - **Pattern:**
    - **Source candle** `i`: a down-close candle.
    - **Liquidity clear:** one of the next candles up to and including the engulf trades below `low[i]`.
    - **Engulf:** the first candle `e` in `i+1..i+4` that closes above `open[i]`.
  - **Zone:** from the lowest low of `i..e` up to `open[i]`. Entry reference = source open.
  - **Known at** the engulf candle's close.
  - **Kind** `ms_ob`, with the same priority as an OB. Setting `use_morning_star: bool = True`.
  - **Builder's call:** the "source candle digs into a liquidity pool" condition is not checked
    separately; the CRT sweep already supplies the liquidity context.
- **POI and entries:**
  - The CISD block zone is the LSC candle's open to the sweep extreme.
  - **Signal fields:** `poi_kind`, `poi_top`, `poi_bottom`, `eq` (equilibrium used, or None).
  - **The 3R check:**
    - If 3R fits from the CISD close, the signal is a market entry and the POI is `cisd_ob`.
    - Otherwise, try a limit on the POI edges price reaches first:
      - the proximal edge of an unmitigated LTF FVG (`ltf_fvg`);
      - the LSC open (`cisd_ob`).
    - Otherwise, reject with `no_room_for_3r`.
    - This is today's logic, with the POI named.
- **Live snapshot:**
  - **Signal rows** gain `poi_kind/poi_top/poi_bottom/eq/level_type` and a `checks` list.
  - **Forming rows** gain the CISD-block-to-be (LSC open → sweep) as `poi_top/poi_bottom` and a
    `checks` list, where the last item is pending.
  - **The checks** (in order): CRT sweep of C1 (side) → key level tapped (kind, timeframe) → in
    premium/discount → CISD close on the entry timeframe → 3R fits before the C1 opposite side.
    Each is `{label, ok: true|false|null}`.

## Dashboard (builder's call on visuals, structure approved)

```
┌ CISD Signal Bot · updated 12 min ago ⟳ ───────────────────────────────────────┐
│ EURUSD 1.0842 4H▲ D▼ W▼ CRT-D1: swept high → SELL │ GBPUSD … │ XAUUSD …        │
├──────────────────────┬─────────────────────────────────────────────────────────┤
│ [Forming 2][Live 1]  │ EURUSD · SELL · D1 → 1H entry   [Key TF][Entry TF]      │
│ [Closed 7]  [All ▾]  │ ┌───────────────────────────────────────────────────┐   │
│ ▌EURUSD SELL D1      │ │  ░░ KEY LEVEL D1 FVG (amber band) ░░               │   │
│ ▌forming · 12m ago   │ │  ▒ POI CISD-OB (blue band) ▒   — TP — SL — Entry   │   │
│ ▌XAUUSD BUY H4 live  │ │  C1 high/low dotted, markers: tap, CISD, fill      │   │
│ …                    │ └───────────────────────────────────────────────────┘   │
│ Closed: 5W 2L +13R   │ Checklist ✓✓✓✓·   │ Trade: entry SL TP risk status     │
└──────────────────────┴─────────────────────────────────────────────────────────┘
```

- **Shaded bands:** drawn with a Lightweight Charts series primitive (`series.attachPrimitive`).
  - Key level: amber band from the level's start time onward.
  - POI: blue band from the LSC time onward.
  - C1: a grey box over the C1 candle's time span, plus dotted lines at its high and low.
- **Default selection:** the newest forming setup, else live, else closed. With no setups at all, the
  chart shows the first symbol's key timeframe with the current C1 range.
- **Layout:**
  - Desktop: sidebar plus chart.
  - Under 900px: stacked, with the list first and the chart below.
  - Dark theme. Colour is never the only cue: BUY/SELL and won/lost are also written out.

## What is left to the builder

Exact styling, how the empty-state text is worded, marker shapes, the test data fixtures.
