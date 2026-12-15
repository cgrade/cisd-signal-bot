"""Signal engine: key-level tap on the higher timeframe -> CISD on the lower timeframe -> trade plan.

Everything is evaluated in time order, and a fact (swing, level, bias) is only used once its
``known_at`` is not later than the lower-timeframe candle being examined.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

from .cisd import watch_cisd
from .config import Profile, Settings
from .data import resample_ohlc, _TF_LENGTH
from .levels import PRIORITY, KeyLevel, find_fvgs, find_order_blocks, swing_levels
from .structure import Swing, dealing_range, find_swings, structure_bias


@dataclass
class Signal:
    profile: str
    direction: int              # +1 buy, -1 sell
    time: pd.Timestamp          # close time of the confirmation candle (signal is actionable now)
    entry_type: str             # 'market' or 'limit'
    entry: float
    sl: float
    tp: float
    rr: float                   # reward:risk after spread
    level_kind: str
    level_type: str
    level_bottom: float
    level_top: float
    tap_time: pd.Timestamp
    trigger: str
    expiry: pd.Timestamp | None = None
    lsc_time: pd.Timestamp | None = None     # open time of the liquidity-seeking candle
    sweep_time: pd.Timestamp | None = None   # open time of the candle with the sweep extreme
    sweep: float | None = None               # the sweep extreme (stop sits beyond it)

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Rejected:
    profile: str
    time: pd.Timestamp
    direction: int
    level_kind: str
    reason: str
    detail: str = ""


@dataclass
class EngineResult:
    signals: list[Signal]
    rejected: list[Rejected]
    open_watch: dict | None     # a CISD watch still waiting at the end of the data (live use)


def _ns(col: pd.Series) -> np.ndarray:
    return col.dt.tz_convert(None).to_numpy()


def _t64(ts: pd.Timestamp) -> np.datetime64:
    return ts.tz_convert(None).to_datetime64()


def _first_index(mask_from: int, values: np.ndarray, cmp) -> int:
    if mask_from >= len(values):
        return len(values)
    hit = cmp(values[mask_from:])
    return mask_from + int(hit.argmax()) if hit.any() else len(values)


def rr_after_spread(direction: int, entry: float, sl: float, tp: float, spread: float) -> float:
    if direction == 1:
        risk, reward = entry + spread - sl, tp - (entry + spread)
    else:
        risk, reward = sl + spread - entry, entry - (tp + spread)
    return reward / risk if risk > 0 else -np.inf


def generate_signals(base: pd.DataFrame, profile: Profile, settings: Settings,
                     pip: float, spread_pips: float) -> EngineResult:
    s = settings
    spread = spread_pips * pip
    data_end = base.index[-1] + pd.Timedelta("15min")

    htf = resample_ohlc(base, profile.key_tf)
    ltf = resample_ohlc(base, profile.cisd_tf)
    ltf = ltf[ltf["close_time"] <= data_end]          # only complete lower-timeframe candles
    bias_df = htf if profile.bias_tf == profile.key_tf else resample_ohlc(base, profile.bias_tf)

    htf_swings = find_swings(htf, s.swing_left, s.swing_right)
    htf_bias, htf_breaks = structure_bias(htf, htf_swings)
    if bias_df is htf:
        hb_bias = htf_bias
    else:
        hb_bias, _ = structure_bias(bias_df, find_swings(bias_df, s.swing_left, s.swing_right))

    levels: list[KeyLevel] = []
    if s.use_fvg:
        levels += [g for g in find_fvgs(htf, s.fvg_rejection_ratio) if g.meta["fvg_type"] in s.fvg_types]
    if s.use_order_blocks:
        levels += find_order_blocks(htf, htf_breaks)
    if s.use_swing_levels:
        levels += swing_levels(htf_swings)

    o, h, l, c = (ltf[k].to_numpy() for k in ("open", "high", "low", "close"))
    ltf_open = ltf.index
    ct = ltf["close_time"]
    n = len(ltf)

    # First lower-timeframe candle that trades into each level after it is known (= the tap; it also
    # mitigates the level, so a level is used at most once).
    touched: dict[int, list[KeyLevel]] = {}
    for lv in levels:
        k0 = int(ltf_open.searchsorted(lv.known_at, "left"))
        if lv.direction == 1:
            k = _first_index(k0, l, lambda x, t=lv.top: x <= t)
        else:
            k = _first_index(k0, h, lambda x, b=lv.bottom: x >= b)
        if k < n:
            touched.setdefault(k, []).append(lv)

    # When each HTF swing is first traded through (no longer a valid target after that).
    taken: dict[int, int] = {}
    for idx, sw in enumerate(htf_swings):
        k0 = int(ltf_open.searchsorted(sw.known_at, "left"))
        if sw.kind == "high":
            taken[idx] = _first_index(k0, h, lambda x, p=sw.price: x > p)
        else:
            taken[idx] = _first_index(k0, l, lambda x, p=sw.price: x < p)

    ltf_sw = find_swings(ltf, 1, 1)
    sub_hi = tuple(np.array(v) for v in zip(*[(w.i, w.i + 1, w.price) for w in ltf_sw if w.kind == "high"])) \
        or (np.array([], int), np.array([], int), np.array([]))
    sub_lo = tuple(np.array(v) for v in zip(*[(w.i, w.i + 1, w.price) for w in ltf_sw if w.kind == "low"])) \
        or (np.array([], int), np.array([], int), np.array([]))
    ltf_fvgs = find_fvgs(ltf, s.fvg_rejection_ratio)

    htf_ct = _ns(htf["close_time"])
    bias_ct = _ns(bias_df["close_time"])

    def bias_at(ct_arr, arr, t) -> int:
        i = int(np.searchsorted(ct_arr, _t64(t), "right")) - 1
        return int(arr[i]) if i >= 0 else 0

    signals: list[Signal] = []
    rejected: list[Rejected] = []
    open_watch = None
    busy_until = -1

    for k in sorted(touched):
        t_open = ltf_open[k]
        cands = sorted(touched[k], key=lambda x: PRIORITY[x.kind])
        if k <= busy_until:
            for lv in cands:
                rejected.append(Rejected(profile.name, t_open, lv.direction, lv.kind, "busy_watching"))
            continue
        b = bias_at(htf_ct, htf_bias, t_open)
        bb = bias_at(bias_ct, hb_bias, t_open)
        for lv in cands:
            if b == 0 or lv.direction != b:
                rejected.append(Rejected(profile.name, t_open, lv.direction, lv.kind, "against_bias"))
                continue
            if s.require_bias_agreement and bb != b:
                rejected.append(Rejected(profile.name, t_open, lv.direction, lv.kind, "bias_tf_disagrees"))
                continue
            if s.use_premium_discount:
                upto = int(np.searchsorted(htf_ct, _t64(t_open), "right")) - 1
                rng = dealing_range(htf, htf_swings, lv.direction, upto, known_by=t_open) if upto >= 0 else None
                if rng is None:
                    rejected.append(Rejected(profile.name, t_open, lv.direction, lv.kind, "no_dealing_range"))
                    continue
                eq = (rng[0] + rng[1]) / 2
                if (lv.direction == 1 and lv.mid > eq) or (lv.direction == -1 and lv.mid < eq):
                    rejected.append(Rejected(profile.name, t_open, lv.direction, lv.kind,
                                             "not_in_discount" if lv.direction == 1 else "not_in_premium"))
                    continue

            res = watch_cisd(o, h, l, c, start=k, direction=lv.direction, level_bottom=lv.bottom,
                             level_top=lv.top, sub=sub_hi if lv.direction == 1 else sub_lo, settings=s)
            busy_until = res.end_idx
            if not res.ok:
                if res.reason == "pending":
                    open_watch = {"profile": profile.name, "direction": lv.direction, "level_kind": lv.kind,
                                  "level_bottom": lv.bottom, "level_top": lv.top, "tap_time": t_open}
                else:
                    rejected.append(Rejected(profile.name, t_open, lv.direction, lv.kind, res.reason))
                break
            sig = _build_signal(res, lv, k, profile, s, spread, pip, o, h, l, c, ct, htf_swings, taken,
                                ltf_fvgs, rejected)
            if sig is not None:
                signals.append(sig)
            break

    return EngineResult(signals, rejected, open_watch)


def _build_signal(res, lv: KeyLevel, k: int, profile: Profile, s: Settings, spread: float, pip: float,
                  o, h, l, c, ct, htf_swings: list[Swing], taken: dict[int, int], ltf_fvgs,
                  rejected: list[Rejected]) -> Signal | None:
    d = lv.direction
    j = res.confirm_idx
    t_sig = ct.iloc[j]
    tap_time = ct.index[k]

    def reject(reason: str, detail: str = "") -> None:
        rejected.append(Rejected(profile.name, t_sig, d, lv.kind, reason, detail))

    if s.sessions and not any(a <= t_sig.hour < b for a, b in s.sessions):
        reject("outside_session")
        return None

    sl = res.extreme - d * s.sl_buffer_pips * pip
    price = c[j]
    want = "high" if d == 1 else "low"
    targets = []
    for idx, sw in enumerate(htf_swings):
        if sw.kind != want or sw.known_at > t_sig or taken[idx] <= j:
            continue
        if s.target_term == "intermediate" and (sw.term != "intermediate" or sw.term_known_at > t_sig):
            continue
        if (sw.price - price) * d > 0:
            targets.append(sw.price)
    if not targets:
        reject("no_target")
        return None
    tp = min(targets) if d == 1 else max(targets)

    rr = rr_after_spread(d, price, sl, tp, spread)
    common = dict(profile=profile.name, direction=d, time=t_sig, sl=float(sl), tp=float(tp),
                  level_kind=lv.kind, level_type=lv.meta.get("fvg_type", lv.kind),
                  level_bottom=lv.bottom, level_top=lv.top, tap_time=tap_time, trigger=res.trigger,
                  lsc_time=ct.index[res.lsc_idx], sweep_time=ct.index[res.extreme_idx],
                  sweep=float(res.extreme))
    if rr >= s.min_rr:
        return Signal(entry_type="market", entry=float(price), rr=float(rr), **common)
    if not s.allow_refined_entry:
        reject("rr_below_min", f"{rr:.2f}")
        return None

    # Refined entries inside the confirmation leg: LTF FVGs formed after the sweep and not yet
    # traded back into, or the LSC's open (Techriz: mark the order block from the open).
    entries = []
    for g in ltf_fvgs:
        c3 = g.meta["i"]
        if g.direction != d or not (res.extreme_idx < c3 <= j):
            continue
        edge = g.top if d == 1 else g.bottom
        after = l[c3 + 1:j + 1] if d == 1 else h[c3 + 1:j + 1]
        if len(after) and ((after <= edge).any() if d == 1 else (after >= edge).any()):
            continue
        entries.append(edge)
    lsc = res.lsc_idx
    if (c[lsc] - o[lsc]) * d < 0:
        entries.append(o[lsc])
    good = [(e, rr_after_spread(d, e, sl, tp, spread)) for e in entries
            if (price - e) * d > 0 and (e - sl) * d > 0]
    good = [(e, r) for e, r in good if r >= s.min_rr]
    if not good:
        reject("rr_below_min", f"market {rr:.2f}")
        return None
    e, r = max(good, key=lambda x: x[0] * d)   # the one price reaches first
    expiry = t_sig + s.limit_expiry_bars * _TF_LENGTH[profile.cisd_tf]
    return Signal(entry_type="limit", entry=float(e), rr=float(r), expiry=expiry, **common)
