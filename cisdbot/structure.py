"""Market structure: swing points, bias from body-close breaks, dealing range.

Swing high (Arjo): a candle whose high is above the highs of the candle(s) on its left and right.
It is only *known* once the right-hand candle(s) have closed.
Short-term high = any swing high. Intermediate-term high = a swing high with a lower swing high
immediately before and after it in the sequence of swing highs. Lows mirror.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class Swing:
    i: int                  # bar index of the swing candle
    time: pd.Timestamp      # open time of the swing candle
    price: float
    kind: str               # 'high' or 'low'
    known_at: pd.Timestamp  # close time of the candle that confirms it
    term: str = "short"     # 'short' or 'intermediate'
    term_known_at: pd.Timestamp | None = None  # when the 'intermediate' label became known


@dataclass(frozen=True)
class Break:
    i: int            # bar whose body close broke the level
    direction: int    # +1 broke a swing high, -1 broke a swing low
    level: float
    swing_i: int


def find_swings(df: pd.DataFrame, left: int = 1, right: int = 1) -> list[Swing]:
    h, l = df["high"].to_numpy(), df["low"].to_numpy()
    close_time = df["close_time"].to_numpy()
    times = df.index
    out: list[Swing] = []
    for i in range(left, len(df) - right):
        if h[i] > h[i - left:i].max() and h[i] > h[i + 1:i + right + 1].max():
            out.append(Swing(i, times[i], float(h[i]), "high", pd.Timestamp(close_time[i + right])))
        if l[i] < l[i - left:i].min() and l[i] < l[i + 1:i + right + 1].min():
            out.append(Swing(i, times[i], float(l[i]), "low", pd.Timestamp(close_time[i + right])))
    return _label_terms(out)


def _label_terms(swings: list[Swing]) -> list[Swing]:
    labelled = {id(s): s for s in swings}
    for kind, better in (("high", np.greater), ("low", np.less)):
        seq = [s for s in swings if s.kind == kind]
        for a, b, c in zip(seq, seq[1:], seq[2:]):
            if better(b.price, a.price) and better(b.price, c.price):
                # an intermediate-term swing is confirmed only when the next swing is known
                labelled[id(b)] = Swing(b.i, b.time, b.price, b.kind, b.known_at,
                                        "intermediate", c.known_at)
    return [labelled[id(s)] for s in swings]


def structure_bias(df: pd.DataFrame, swings: list[Swing]) -> tuple[np.ndarray, list[Break]]:
    """Bias per bar (+1 bullish, -1 bearish, 0 unknown) as known at that bar's close.

    The levels that can be broken are the most recent swing high and swing low already known before
    the bar opened. Only a candle body close beyond them counts; wicks are sweeps, not breaks.
    """
    n = len(df)
    c = df["close"].to_numpy()
    opens = df.index
    pending = sorted(swings, key=lambda s: s.known_at)
    bias = np.zeros(n, dtype=int)
    breaks: list[Break] = []
    cur = 0
    last_high: Swing | None = None
    last_low: Swing | None = None
    p = 0
    for i in range(n):
        while p < len(pending) and pending[p].known_at <= opens[i]:
            s = pending[p]
            if s.kind == "high":
                last_high = s
            else:
                last_low = s
            p += 1
        if last_high is not None and c[i] > last_high.price:
            cur = 1
            breaks.append(Break(i, 1, last_high.price, last_high.i))
            last_high = None
        elif last_low is not None and c[i] < last_low.price:
            cur = -1
            breaks.append(Break(i, -1, last_low.price, last_low.i))
            last_low = None
        bias[i] = cur
    return bias, breaks


def dealing_range(df: pd.DataFrame, swings: list[Swing], direction: int, upto: int,
                  known_by: pd.Timestamp | None = None) -> tuple[float, float] | None:
    """Range used for premium/discount, from bars 0..upto and facts known by ``known_by``.

    Bullish: anchored on the most recent *intermediate-term* swing low (Arjo's protected low: lower
    than the swing lows either side of it), up to the highest high since. Falls back to the most recent
    swing low if no intermediate-term low is known yet. Bearish mirrors. None if no swing is known.
    """
    if known_by is None:
        known_by = df["close_time"].iloc[upto]
    kind = "low" if direction == 1 else "high"
    known = [s for s in swings if s.kind == kind and s.known_at <= known_by and s.i <= upto]
    if not known:
        return None
    major = [s for s in known if s.term == "intermediate" and s.term_known_at <= known_by]
    anchor = major[-1] if major else known[-1]
    seg = df.iloc[anchor.i:upto + 1]
    if direction == 1:
        return anchor.price, float(seg["high"].max())
    return float(seg["low"].min()), anchor.price
