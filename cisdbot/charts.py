"""Draw backtest trades so a person can check the bot reads setups the way they would.

Each chart has two panels:
  left  - key-level timeframe: candles, swing points (as known by the end), the key level, the target,
          and the bias at the moment of the tap.
  right - CISD timeframe: the tap, the liquidity-seeking candle (LSC), the sweep extreme, the
          confirmation candle, and entry / stop / target lines through to the exit.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import PROFILES, Settings
from .data import resample_ohlc
from .structure import find_swings, structure_bias

UP, DOWN = "#26a69a", "#ef5350"
SIDE = {1: "BUY", -1: "SELL"}
BIAS = {1: "bullish", -1: "bearish", 0: "none"}


def select_trades(trades: pd.DataFrame, n: int = 24) -> pd.DataFrame:
    """Up to n filled trades, half winners and half losers, spread evenly over time."""
    done = trades[trades["outcome"].isin(["tp", "sl"])].copy()
    done["time"] = pd.to_datetime(done["time"], utc=True)
    done = done.sort_values("time")
    wins, losses = done[done["r"] > 0], done[done["r"] <= 0]
    k_w = min(len(wins), n // 2)
    k_l = min(len(losses), n - k_w)
    k_w = min(len(wins), n - k_l)

    def spread(df: pd.DataFrame, k: int) -> pd.DataFrame:
        if k <= 0:
            return df.iloc[0:0]
        pos = np.unique(np.linspace(0, len(df) - 1, k).round().astype(int))
        return df.iloc[pos]

    return pd.concat([spread(wins, k_w), spread(losses, k_l)]).sort_values("time")


def _candles(ax, df: pd.DataFrame) -> None:
    x = np.arange(len(df))
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    col = np.where(c >= o, UP, DOWN)
    ax.vlines(x, l, h, colors=col, linewidth=0.8, zorder=2)
    body = np.maximum(np.abs(c - o), (h.max() - l.min()) * 0.001)
    ax.bar(x, body, bottom=np.minimum(o, c), color=col, width=0.7, zorder=3, linewidth=0)
    ax.set_xlim(-1, len(df))


def _pos(df: pd.DataFrame, t) -> float:
    if t is None or pd.isna(t):
        return np.nan
    t = pd.Timestamp(t)
    t = t.tz_localize("UTC") if t.tz is None else t
    return float(min(df.index.searchsorted(t, "right") - 1, len(df) - 1))


def _ticks(ax, df: pd.DataFrame, fmt: str) -> None:
    k = max(1, len(df) // 6)
    pos = list(range(0, len(df), k))
    ax.set_xticks(pos)
    ax.set_xticklabels([df.index[p].strftime(fmt) for p in pos], fontsize=7)


def draw_trade(row: pd.Series, base: pd.DataFrame, settings: Settings, path: Path, pip: float,
               symbol: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    prof = PROFILES[row["profile"]]
    t = {k: pd.to_datetime(row.get(k), utc=True) if pd.notna(row.get(k)) else None
         for k in ("time", "tap_time", "fill_time", "exit_time", "lsc_time", "sweep_time")}
    end = t["exit_time"] or t["time"]

    htf_all = resample_ohlc(base, prof.key_tf)
    ltf_all = resample_ohlc(base, prof.cisd_tf)

    # bias at the tap, as the engine saw it
    sw_all = find_swings(htf_all, settings.swing_left, settings.swing_right)
    bias_arr, _ = structure_bias(htf_all, sw_all)
    i_b = int(htf_all["close_time"].searchsorted(t["tap_time"], "right")) - 1
    key_bias = int(bias_arr[i_b]) if i_b >= 0 else 0
    if prof.bias_tf != prof.key_tf:
        bdf = resample_ohlc(base, prof.bias_tf)
        bb, _ = structure_bias(bdf, find_swings(bdf, settings.swing_left, settings.swing_right))
        j_b = int(bdf["close_time"].searchsorted(t["tap_time"], "right")) - 1
        hi_bias = int(bb[j_b]) if j_b >= 0 else 0
    else:
        hi_bias = key_bias

    i_end = int(htf_all.index.searchsorted(end, "right"))
    htf = htf_all.iloc[max(0, i_end - 70):i_end + 3]
    k_tap = int(ltf_all.index.searchsorted(t["tap_time"], "left"))
    k_end = int(ltf_all.index.searchsorted(end, "right"))
    ltf = ltf_all.iloc[max(0, k_tap - 50):min(len(ltf_all), max(k_end + 8, k_tap + 40), k_tap + 260)]

    d = int(row["direction"])
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(16, 6.5), gridspec_kw={"width_ratios": [1, 1.35]})

    # ---- left: key-level timeframe
    _candles(a1, htf)
    a1.axhspan(row["level_bottom"], row["level_top"] if row["level_top"] > row["level_bottom"]
               else row["level_bottom"] + pip, xmin=0, xmax=1, color="#ffd54f", alpha=0.35, zorder=1)
    off = htf_all.index.get_indexer([htf.index[0]])[0]
    for s in sw_all:
        if off <= s.i < off + len(htf) and s.known_at <= end:
            y = s.price
            a1.plot(s.i - off, y, marker="v" if s.kind == "high" else "^",
                    color="#5c6bc0" if s.term == "short" else "#1a237e",
                    markersize=5 if s.term == "short" else 8, zorder=4)
    a1.axhline(row["tp"], color="green", linestyle="--", linewidth=1)
    a1.axvline(_pos(htf, t["tap_time"]), color="gray", linestyle=":", linewidth=1)
    a1.set_title(f"{prof.key_tf} key level ({row['level_type']}) | bias at tap: {prof.key_tf} "
                 f"{BIAS[key_bias]}, {prof.bias_tf} {BIAS[hi_bias]}", fontsize=9)
    _ticks(a1, htf, "%m-%d")
    a1.grid(alpha=0.2)

    # ---- right: CISD timeframe
    _candles(a2, ltf)
    a2.axhspan(row["level_bottom"], row["level_top"] if row["level_top"] > row["level_bottom"]
               else row["level_bottom"] + pip, color="#ffd54f", alpha=0.35, zorder=1)
    x_sig, x_fill, x_exit = _pos(ltf, t["time"] - pd.Timedelta("1s")), _pos(ltf, t["fill_time"]), _pos(ltf, t["exit_time"])
    x_from = x_fill if not np.isnan(x_fill) else x_sig
    x_to = x_exit if not np.isnan(x_exit) else len(ltf) - 1
    for y, colr, lab in ((row["entry"], "#1565c0", "entry"), (row["sl"], "red", "SL"), (row["tp"], "green", "TP")):
        a2.hlines(y, x_from - 3, x_to + 1, colors=colr, linewidth=1.2, label=f"{lab} {y:.5g}")
    marks = [("tap_time", "o", "#ff9800", "tap"), ("lsc_time", "s", "#6a1b9a", "LSC"),
             ("sweep_time", "x", "black", "sweep")]
    for key, m, colr, lab in marks:
        x = _pos(ltf, t[key])
        if not np.isnan(x):
            ix = int(x)
            y = ltf["low"].iloc[ix] if d == 1 else ltf["high"].iloc[ix]
            a2.plot(x, y - d * (ltf["high"].max() - ltf["low"].min()) * 0.015, marker=m, color=colr,
                    markersize=8, linestyle="none", label=lab, zorder=5)
    if not np.isnan(x_sig):
        a2.plot(x_sig, ltf["close"].iloc[int(x_sig)], marker="*", color="#00bcd4", markersize=14,
                linestyle="none", label=f"CISD close ({row['trigger']})", zorder=6)
    if not np.isnan(x_exit):
        a2.plot(x_exit, row["exit"], marker="D", color="green" if row["r"] > 0 else "red",
                markersize=7, linestyle="none", label=f"exit {row['outcome']}", zorder=6)
    a2.legend(fontsize=7, loc="best")
    _ticks(a2, ltf, "%m-%d %H:%M")
    a2.grid(alpha=0.2)
    a2.set_title(f"{prof.cisd_tf} confirmation | {row['entry_type']} entry, RR {row['rr']:.2f} | "
                 f"result {row['r']:+.2f}R", fontsize=9)

    fig.suptitle(f"{symbol} {SIDE[d]} — {row['profile']} profile — signal {t['time']:%Y-%m-%d %H:%M} UTC",
                 fontsize=11)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=110)
    plt.close(fig)


def chart_trades(trades: pd.DataFrame, base: pd.DataFrame, settings: Settings, out: Path,
                 symbol: str, pip: float, n: int = 24) -> Path:
    """Draw a sample of trades and write README.md (renders on GitHub) listing them."""
    out = Path(out)
    picks = select_trades(trades, n)
    lines = [f"# {symbol} trade charts ({len(picks)} sample trades)", "",
             "Left: key-level timeframe (yellow = key level, triangles = swing points, dark = "
             "intermediate-term, green dashed = target, dotted = tap). Right: confirmation timeframe "
             "(orange = tap, purple square = liquidity-seeking candle, x = sweep extreme, star = CISD "
             "close, diamond = exit).", "",
             "| # | Signal (UTC) | Profile | Side | Level | Trigger | Entry | RR | Result | Chart |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    gallery = []
    for k, (_, row) in enumerate(picks.iterrows(), 1):
        ts = pd.Timestamp(row["time"])
        name = f"{k:02d}_{ts:%Y-%m-%d_%H%M}_{row['profile']}_{SIDE[int(row['direction'])]}_{row['outcome']}.png"
        draw_trade(row, base, settings, out / name, pip, symbol)
        lines.append(f"| {k} | {ts:%Y-%m-%d %H:%M} | {row['profile']} | {SIDE[int(row['direction'])]} | "
                     f"{row['level_type']} | {row['trigger']} | {row['entry_type']} | {row['rr']:.2f} | "
                     f"{row['r']:+.2f}R | [chart]({name}) |")
        gallery += ["", f"### {k}. {ts:%Y-%m-%d %H:%M} {SIDE[int(row['direction'])]} — {row['r']:+.2f}R",
                    "", f"![trade {k}]({name})"]
    lines += gallery
    (out / "README.md").write_text("\n".join(lines) + "\n")
    return out
