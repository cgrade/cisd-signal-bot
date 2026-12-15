"""CISD (change in state of delivery) confirmation on the lower timeframe — Techriz's model.

Buy side (sell mirrors):
- The candle that taps the key level is the first liquidity-seeking candle (LSC).
- Track the sweep extreme (lowest low since the tap). When a new extreme prints, the LSC becomes that
  candle if it closed down, else the most recent down-close candle in the watch, else that candle.
- Confirmed when a candle BODY closes above the LSC trigger (its high, or its open), or above the most
  recent lower-timeframe swing high formed after the tap (sub-structure break).
- Cancelled when a candle closes below the level's bottom (price ran through it), or after max bars.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .config import Settings


@dataclass(frozen=True)
class CisdResult:
    ok: bool
    reason: str = ""
    confirm_idx: int = -1
    extreme: float = float("nan")
    extreme_idx: int = -1
    lsc_idx: int = -1
    trigger: str = ""
    end_idx: int = -1     # last bar the watch looked at


def watch_cisd(o: np.ndarray, h: np.ndarray, l: np.ndarray, c: np.ndarray, *, start: int,
               direction: int, level_bottom: float, level_top: float,
               sub: tuple[np.ndarray, np.ndarray, np.ndarray], settings: Settings,
               stop: int | None = None) -> CisdResult:
    """Watch bars start..stop-1. ``sub`` = (swing_i, confirm_i, price) of opposite-side LTF swings
    (swing highs for buys, lows for sells); a swing counts once confirm_i < current bar."""
    n = len(c) if stop is None else min(stop, len(c))
    d = direction
    # Work in "buy space": for sells flip prices so the same logic applies.
    if d == 1:
        O, H, L, C = o, h, l, c
        bottom = level_bottom
        sub_i, sub_conf, sub_px = sub
    else:
        O, H, L, C = -o, -l, -h, -c
        bottom = -level_top
        sub_i, sub_conf, sub_px = sub[0], sub[1], -sub[2]

    def down(i: int) -> bool:
        return C[i] < O[i]

    def trigger_px(i: int) -> float:
        return H[i] if settings.cisd_trigger == "high" else O[i]

    lsc = start
    extreme, extreme_idx = L[start], start
    last = start
    for j in range(start + 1, n):
        last = j
        if j - start > settings.cisd_max_bars:
            return CisdResult(False, "expired", end_idx=j)
        new_extreme = L[j] < extreme
        ext, ext_i = (L[j], j) if new_extreme else (extreme, extreme_idx)
        # 1) body close above the current LSC
        if C[j] > trigger_px(lsc):
            return _done(d, j, ext, ext_i, lsc, "lsc", )
        # 2) sub-structure break: most recent LTF swing high formed after the tap and known now
        if settings.use_substructure_break and len(sub_i):
            mask = (sub_i >= start) & (sub_conf < j)
            if mask.any():
                px = sub_px[mask][-1]
                if C[j] > px:
                    return _done(d, j, ext, ext_i, lsc, "substructure")
        if C[j] < bottom:
            return CisdResult(False, "level_broken", end_idx=j)
        if new_extreme:
            extreme, extreme_idx = ext, ext_i
            if down(j):
                lsc = j
            else:
                prev = [k for k in range(j - 1, start - 1, -1) if down(k)]
                lsc = prev[0] if prev else j
    return CisdResult(False, "pending", extreme=float(extreme if d == 1 else -extreme),
                      extreme_idx=extreme_idx, lsc_idx=lsc, end_idx=last)


def _done(d: int, j: int, ext: float, ext_i: int, lsc: int, trigger: str) -> CisdResult:
    return CisdResult(True, "", j, float(ext if d == 1 else -ext), ext_i, lsc, trigger, j)
