"""Draw backtest trades so a person can check the bot reads setups the way they would.

Each chart has two panels, one above the other:
  top    - CRT / key-level timeframe: the range candle C1 (grey band, its high and low), the key level
           (yellow), and entry / stop / take-profit from the signal to the exit.
  bottom - entry timeframe: the tap, the candle that dug in (LSC), the CISD close, and the same lines.
A short plain-language summary of the setup is printed on the chart.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import PROFILES, Settings
from .data import resample_ohlc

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


def _line(ax, y, x0, x1, color, label, style="-", side="right") -> None:
    if y is None or pd.isna(y):
        return
    ax.hlines(y, x0, x1, colors=color, linewidth=1.4, linestyles=style, zorder=4)
    ax.annotate(f"{label} {y:.5g}", xy=(x1 if side == "right" else x0, y), xytext=(4 if side == "right" else -4, 0),
                textcoords="offset points", va="center", ha="left" if side == "right" else "right",
                fontsize=8, color=color, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8), zorder=6)


def _mark(ax, df, t, d, text, color, marker, above):
    x = _pos(df, t)
    if np.isnan(x):
        return
    ix = int(x)
    rng = df["high"].max() - df["low"].min()
    y = df["high"].iloc[ix] + rng * 0.03 if above else df["low"].iloc[ix] - rng * 0.03
    ax.plot(x, y, marker=marker, color=color, markersize=9, linestyle="none", zorder=7)
    ax.annotate(text, (x, y), xytext=(0, 9 if above else -12), textcoords="offset points", ha="center",
                fontsize=8, color=color, fontweight="bold", zorder=7)


def _summary(row, prof, d: int) -> str:
    side = SIDE[d]
    f = lambda x: f"{x:.5g}"  # noqa: E731
    parts = []
    if pd.notna(row.get("crt_high")):
        swept = "high" if d == -1 else "low"
        target = row["crt_low"] if d == -1 else row["crt_high"]
        parts.append(f"C1 ({prof.key_tf}) range {f(row['crt_low'])}–{f(row['crt_high'])}. "
                     f"C2 swept the {swept} into a {row['level_type']} key level, sweep {f(row['sweep'])}.")
        room = f" CRT target {f(target)}."
    else:
        parts.append(f"{prof.key_tf} {row['level_type']} key level tapped.")
        room = ""
    parts.append(f"{prof.cisd_tf} CISD ({row['trigger']}) → {side} {row['entry_type']} {f(row['entry'])}, "
                 f"SL {f(row['sl'])}, TP {f(row['tp'])} ({row['rr']:g}R).{room}")
    res = {"tp": "take-profit hit", "sl": "stopped out"}.get(row["outcome"], row["outcome"])
    parts.append(f"Result: {res} ({row['r']:+.2f}R).")
    return "\n".join(parts)


def draw_trade(row: pd.Series, base: pd.DataFrame, settings: Settings, path: Path, pip: float,
               symbol: str) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    prof = PROFILES[row["profile"]]
    t = {k: pd.to_datetime(row.get(k), utc=True) if pd.notna(row.get(k)) else None
         for k in ("time", "tap_time", "fill_time", "exit_time", "lsc_time", "sweep_time", "crt_time")}
    end = t["exit_time"] or t["time"]
    d = int(row["direction"])
    above = d == -1      # sell setups are marked above the candles, buys below

    htf_all = resample_ohlc(base, prof.key_tf)
    ltf_all = resample_ohlc(base, prof.cisd_tf)
    start_t = t["crt_time"] or t["tap_time"]
    i0 = int(htf_all.index.searchsorted(start_t, "left"))
    i1 = int(htf_all.index.searchsorted(end, "right"))
    htf = htf_all.iloc[max(0, i0 - 22):min(len(htf_all), i1 + 4)]
    k_tap = int(ltf_all.index.searchsorted(t["tap_time"], "left"))
    k_end = int(ltf_all.index.searchsorted(end, "right"))
    ltf = ltf_all.iloc[max(0, k_tap - 24):min(len(ltf_all), max(k_end + 8, k_tap + 40), k_tap + 220)]

    fig, (a1, a2) = plt.subplots(2, 1, figsize=(14, 10.5), gridspec_kw={"height_ratios": [1, 1.25]})
    for ax, df, fmt in ((a1, htf, "%d %b" if prof.key_tf in ("1D", "1W") else "%d %b %H:%M"),
                        (a2, ltf, "%d %b %H:%M")):
        _candles(ax, df)
        lo_b, hi_b = row["level_bottom"], row["level_top"]
        if row.get("level_kind") != "crt" and pd.notna(lo_b):
            ax.axhspan(lo_b, hi_b if hi_b > lo_b else lo_b + pip, color="#ffd54f", alpha=0.45, zorder=1)
        x_sig = _pos(df, t["time"] - pd.Timedelta("1s"))
        x_end = _pos(df, t["exit_time"]) if t["exit_time"] is not None else len(df) - 1
        x0 = x_sig if not np.isnan(x_sig) else 0
        x1 = max(x_end, x0 + 2)
        if pd.notna(row.get("crt_high")):
            xc = _pos(df, t["crt_time"])
            if ax is a1 and not np.isnan(xc):
                ax.axvspan(xc - 0.45, xc + 0.45, color="#9e9e9e", alpha=0.25, zorder=0)
                ax.annotate("C1", (xc, df["high"].iloc[int(xc)]), xytext=(0, 6), textcoords="offset points",
                            ha="center", fontsize=9, color="#616161", fontweight="bold")
                if int(xc) + 1 < len(df):
                    ax.annotate("C2", (xc + 1, df["high"].iloc[int(xc) + 1]), xytext=(0, 6),
                                textcoords="offset points", ha="center", fontsize=9, color="#616161",
                                fontweight="bold")
            cx0 = 0 if np.isnan(xc) else xc
            _line(ax, row["crt_high"], cx0, x1, "#616161", "CRT high", ":", "left")
            _line(ax, row["crt_low"], cx0, x1, "#616161", "CRT low", ":", "left")
        _line(ax, row["entry"], x0, x1, "#1565c0", "entry")
        _line(ax, row["sl"], x0, x1, "#d32f2f", "SL")
        _line(ax, row["tp"], x0, x1, "#2e7d32", "TP")
        _mark(ax, df, t["tap_time"], d, "tap", "#ef6c00", "o", above)
        if ax is a2:
            _mark(ax, df, t["lsc_time"], d, "LSC", "#6a1b9a", "s", above)
        if not np.isnan(x_sig):
            ix = int(x_sig)
            ax.plot(x_sig, df["close"].iloc[ix], marker="*", color="#00acc1", markersize=15, linestyle="none", zorder=8)
            ax.annotate("CISD", (x_sig, df["close"].iloc[ix]), xytext=(10, 0), textcoords="offset points",
                        fontsize=8, color="#00838f", fontweight="bold", va="center")
        if t["exit_time"] is not None and not np.isnan(x_end):
            ax.plot(x_end, row["exit"], marker="D", color="#2e7d32" if row["r"] > 0 else "#d32f2f",
                    markersize=8, linestyle="none", zorder=8)
        _ticks(ax, df, fmt)
        ax.grid(alpha=0.15)
        ax.margins(x=0.08)
        ax.set_xlim(-1, len(df) + 6)
    a1.set_title(f"{prof.key_tf} — CRT range candle and key level", fontsize=10, loc="left")
    a2.set_title(f"{prof.cisd_tf} — entry: tap, candle that dug in (LSC), CISD close, exit", fontsize=10, loc="left")
    a1.text(0.01, 0.97, _summary(row, prof, d), transform=a1.transAxes, va="top", fontsize=9,
            bbox=dict(boxstyle="round,pad=0.4", fc="white", ec="#bdbdbd", alpha=0.92), zorder=9)

    fig.suptitle(f"{symbol} {SIDE[d]} — {row['profile']} — signal {t['time']:%Y-%m-%d %H:%M} UTC — "
                 f"{row['r']:+.2f}R", fontsize=12, fontweight="bold")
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
             "Top: CRT / key-level timeframe (grey band = C1 range candle, dotted = its high and low, "
             "yellow = key level). Bottom: entry timeframe (orange = tap, purple square = candle that dug "
             "in, star = CISD close, diamond = exit). Blue / red / green = entry / stop / take-profit.", "",
             "| # | Signal (UTC) | Profile | Side | Level | Trigger | Entry | RR | Result | Chart |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    gallery = []
    for k, (_, row) in enumerate(picks.iterrows(), 1):
        ts = pd.Timestamp(row["time"])
        name = f"{k:02d}_{ts:%Y-%m-%d_%H%M}_{row['profile']}_{SIDE[int(row['direction'])]}_{row['outcome']}.png"
        draw_trade(row, base, settings, out / name, pip, symbol)
        lines.append(f"| {k} | {ts:%Y-%m-%d %H:%M} | {row['profile']} | {SIDE[int(row['direction'])]} | "
                     f"{row['level_type']} | {row['trigger']} | {row['entry_type']} | {row['rr']:g} | "
                     f"{row['r']:+.2f}R | [chart]({name}) |")
        gallery += ["", f"### {k}. {ts:%Y-%m-%d %H:%M} {SIDE[int(row['direction'])]} — {row['r']:+.2f}R",
                    "", f"![trade {k}]({name})"]
    lines += gallery
    (out / "README.md").write_text("\n".join(lines) + "\n")
    return out
