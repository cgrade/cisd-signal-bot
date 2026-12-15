"""Turn signals into simulated trades on M15 bid bars, and summarise the results.

Conservative choices: buys pay the spread on entry, sells on exit; if stop and target are both inside
one candle it is a loss; on the candle a limit order fills, only the stop can be hit; gaps fill at the
candle open. One position or pending order at a time.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .config import Settings
from .engine import Signal


def simulate(signals: list[Signal], base: pd.DataFrame, settings: Settings,
             spread: float | None = None) -> pd.DataFrame:
    """Replay signals on M15 bid bars. ``spread`` (price units) is charged on every bar; with
    ``spread=None`` the bars' own ``spread`` column is used (e.g. the broker's recorded spread from an
    MT5 export)."""
    o, h, l, c = (base[k].to_numpy() for k in ("open", "high", "low", "close"))
    idx = base.index
    n = len(base)
    if spread is None:
        if "spread" not in base:
            raise ValueError("no spread given and the bars have no spread column")
        sp = np.nan_to_num(base["spread"].to_numpy(float), nan=float(base["spread"].median()))
    else:
        sp = np.full(n, float(spread))
    rows = []
    free_from = idx[0] - pd.Timedelta("1D") if n else None

    for s in sorted(signals, key=lambda x: x.time):
        row = {**s.as_dict(), "fill": np.nan, "fill_time": pd.NaT, "exit": np.nan, "exit_time": pd.NaT,
               "r": np.nan}
        if n == 0 or s.time < free_from:
            rows.append({**row, "outcome": "skipped_busy"})
            continue
        i = int(idx.searchsorted(s.time, "left"))
        d = s.direction
        fill_i = None
        if s.entry_type == "market":
            if i < n:
                fill_i, fill = i, o[i] + (sp[i] if d == 1 else 0.0)
        else:
            while i < n and idx[i] < s.expiry:
                touched = (l[i] <= s.entry) if d == 1 else (h[i] >= s.entry)
                if touched:
                    fill_i = i
                    px = min(o[i], s.entry) if d == 1 else max(o[i], s.entry)
                    fill = px + (sp[i] if d == 1 else 0.0)
                    break
                if (h[i] >= s.tp) if d == 1 else (l[i] + sp[i] <= s.tp):
                    rows.append({**row, "outcome": "cancelled_target_first"})
                    free_from = idx[i]
                    break
                i += 1
            else:
                end = idx[min(i, n - 1)]
                rows.append({**row, "outcome": "expired" if i < n else "unfilled_at_end"})
                free_from = end
                continue
            if fill_i is None:
                continue
        if fill_i is None:
            rows.append({**row, "outcome": "no_data"})
            continue

        outcome, exit_px, exit_i = "open_at_end", None, n - 1
        for k in range(fill_i, n):
            if d == 1:
                if l[k] <= s.sl:
                    outcome, exit_px, exit_i = "sl", min(o[k], s.sl) if k > fill_i else s.sl, k
                    break
                if k > fill_i or s.entry_type == "market":
                    if h[k] >= s.tp:
                        outcome, exit_px, exit_i = "tp", max(o[k], s.tp) if k > fill_i else s.tp, k
                        break
            else:
                ask_h, ask_l, ask_o = h[k] + sp[k], l[k] + sp[k], o[k] + sp[k]
                if ask_h >= s.sl:
                    outcome, exit_px, exit_i = "sl", max(ask_o, s.sl) if k > fill_i else s.sl, k
                    break
                if k > fill_i or s.entry_type == "market":
                    if ask_l <= s.tp:
                        outcome, exit_px, exit_i = "tp", min(ask_o, s.tp) if k > fill_i else s.tp, k
                        break
        if exit_px is None:
            exit_px = c[n - 1] + (sp[n - 1] if d == -1 else 0.0)
        risk = (fill - s.sl) * d
        r = (exit_px - fill) * d / risk if risk > 0 else np.nan
        rows.append({**row, "fill": fill, "fill_time": idx[fill_i], "exit": exit_px,
                     "exit_time": idx[exit_i], "r": r, "outcome": outcome})
        free_from = idx[exit_i] + pd.Timedelta("15min")

    return pd.DataFrame(rows)


def summarize(trades: pd.DataFrame, settings: Settings) -> dict:
    done = trades[trades["outcome"].isin(["tp", "sl", "open_at_end"])] if len(trades) else trades
    r = done["r"].to_numpy() if len(done) else np.array([])
    equity = settings.starting_equity
    curve = [equity]
    for x in r:
        equity *= 1 + settings.risk_per_trade * x
        curve.append(equity)
    curve = np.array(curve)
    peak = np.maximum.accumulate(curve)
    dd = ((peak - curve) / peak).max() if len(curve) else 0.0
    wins = int((r > 0).sum())
    gross_win, gross_loss = r[r > 0].sum(), -r[r < 0].sum()
    per_year = {}
    if len(done):
        per_year = done.groupby(pd.to_datetime(done["fill_time"]).dt.year)["r"].agg(["count", "sum"]) \
            .rename(columns={"count": "trades", "sum": "total_r"}).round(2).to_dict("index")
    return {
        "signals": int(len(trades)),
        "trades": int(len(r)),
        "wins": wins,
        "win_rate": round(wins / len(r), 4) if len(r) else 0.0,
        "avg_r": round(float(r.mean()), 3) if len(r) else 0.0,
        "total_r": round(float(r.sum()), 2),
        "profit_factor": round(float(gross_win / gross_loss), 2) if gross_loss > 0 else float("inf"),
        "max_drawdown_pct": round(float(dd) * 100, 2),
        "final_equity": round(float(curve[-1]), 2),
        "outcomes": trades["outcome"].value_counts().to_dict() if len(trades) else {},
        "per_year": per_year,
    }
