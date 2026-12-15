"""Key levels (points of interest): fair value gaps, order blocks, swing highs/lows.

Direction +1 = a level to buy from (bullish FVG, bullish OB, swing low); -1 = to sell from.
A level is known only at ``known_at`` (close of its last forming candle).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .structure import Break, Swing


@dataclass
class KeyLevel:
    kind: str                 # 'fvg', 'ob', 'ms_ob' (Morning Star OB) or 'swing'
    direction: int            # +1 buy level, -1 sell level
    bottom: float
    top: float
    start_time: pd.Timestamp  # open time of the first candle of the pattern
    known_at: pd.Timestamp
    meta: dict = field(default_factory=dict)

    @property
    def mid(self) -> float:
        return (self.bottom + self.top) / 2


PRIORITY = {"fvg": 0, "ob": 1, "ms_ob": 1, "swing": 2}  # original spec: FVG > OB > old highs/lows


def find_fvgs(df: pd.DataFrame, rejection_ratio: float = 0.25) -> list[KeyLevel]:
    """Three-candle fair value gaps, classified by the third candle (Arjo).

    Bullish: C2 closes above C1 high (expansion) and C3 low > C1 high. Zone [C1 high, C3 low].
      breakaway  - C3 closes above C2 high (price expected to run without returning)
      rejection  - gap / potential gap (C2 high - C1 high) < rejection_ratio (weakest)
      perfect    - otherwise (C3 consolidates; best to trade from)
    Bearish mirrors.
    """
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    ct = df["close_time"].to_numpy()
    out: list[KeyLevel] = []
    for i in range(2, len(df)):
        a, b = i - 2, i - 1
        if c[b] > h[a] and l[i] > h[a]:
            potential = h[b] - h[a]
            gap = l[i] - h[a]
            if c[i] > h[b]:
                kind = "breakaway"
            elif potential > 0 and gap / potential < rejection_ratio:
                kind = "rejection"
            else:
                kind = "perfect"
            out.append(KeyLevel("fvg", 1, float(h[a]), float(l[i]), df.index[a], pd.Timestamp(ct[i]),
                                {"fvg_type": kind, "c3_close_time": pd.Timestamp(ct[i]), "i": i}))
        elif c[b] < l[a] and h[i] < l[a]:
            potential = l[a] - l[b]
            gap = l[a] - h[i]
            if c[i] < l[b]:
                kind = "breakaway"
            elif potential > 0 and gap / potential < rejection_ratio:
                kind = "rejection"
            else:
                kind = "perfect"
            out.append(KeyLevel("fvg", -1, float(h[i]), float(l[a]), df.index[a], pd.Timestamp(ct[i]),
                                {"fvg_type": kind, "c3_close_time": pd.Timestamp(ct[i]), "i": i}))
    return out


def find_order_blocks(df: pd.DataFrame, breaks: list[Break]) -> list[KeyLevel]:
    """Order block = last opposite-colour candle before the candle whose body close broke structure.

    Bullish: last down-close candle (close < open) at or before the break candle, searched back to the
    broken swing. Zone = that candle's full range (low..high).
    """
    o, c = df["open"].to_numpy(), df["close"].to_numpy()
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    ct = df["close_time"].to_numpy()
    out: list[KeyLevel] = []
    for br in breaks:
        want_down = br.direction == 1
        for j in range(br.i - 1, br.swing_i - 1, -1):
            if (c[j] < o[j]) if want_down else (c[j] > o[j]):
                out.append(KeyLevel("ob", br.direction, float(l[j]), float(h[j]), df.index[j],
                                    pd.Timestamp(ct[br.i]), {"break_i": br.i, "i": j}))
                break
    return out


def swing_levels(swings: list[Swing]) -> list[KeyLevel]:
    """Old lows are buy levels (liquidity below), old highs are sell levels."""
    return [
        KeyLevel("swing", 1 if s.kind == "low" else -1, s.price, s.price, s.time, s.known_at,
                 {"term": s.term, "i": s.i})
        for s in swings
    ]


def find_morning_star_obs(df: pd.DataFrame, max_span: int = 4) -> list[KeyLevel]:
    """Morning Star order block (Techriz, docs/research/techriz-keylevels-notes.md section 4).

    Bullish: a down-close *source* candle i; the first candle e in i+1..i+max_span that closes above
    open[i] is the *engulf*; some candle in i+1..e must trade below low[i] (the liquidity clear, which
    may be the engulf itself). Zone = [lowest low of i..e, open[i]]; entry reference = open[i].
    Known at the engulf candle's close. Bearish mirrors.
    """
    o, h, l, c = (df[k].to_numpy() for k in ("open", "high", "low", "close"))
    ct = df["close_time"].to_numpy()
    out: list[KeyLevel] = []
    n = len(df)
    for i in range(n - 1):
        d = 1 if c[i] < o[i] else -1 if c[i] > o[i] else 0
        if d == 0:
            continue
        for e in range(i + 1, min(i + max_span, n - 1) + 1):
            if (c[e] - o[i]) * d > 0:
                if d == 1 and l[i + 1:e + 1].min() < l[i]:
                    out.append(KeyLevel("ms_ob", 1, float(l[i:e + 1].min()), float(o[i]), df.index[i],
                                        pd.Timestamp(ct[e]), {"i": i, "engulf_i": e, "entry_ref": float(o[i])}))
                elif d == -1 and h[i + 1:e + 1].max() > h[i]:
                    out.append(KeyLevel("ms_ob", -1, float(o[i]), float(h[i:e + 1].max()), df.index[i],
                                        pd.Timestamp(ct[e]), {"i": i, "engulf_i": e, "entry_ref": float(o[i])}))
                break
    return out
