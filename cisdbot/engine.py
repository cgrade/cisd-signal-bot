"""Signal engine.

Two entry models share the same CISD confirmation and the same fixed-R trade plan:

- ``crt`` (default, the owner's model): a CRT range candle (C1) on the key timeframe is swept by the
  next candle (C2) into a fresh key level, then a CISD on the lower timeframe gives the entry. Target is
  a fixed ``tp_r`` R, and only if that fits inside C1's range. See docs/research/crt-notes.md.
- ``classic``: a key-level tap in the direction of market-structure bias, then CISD (kept for comparison).

Everything is evaluated in time order, and a fact (swing, level, bias) is only used once its
``known_at`` is not later than the lower-timeframe candle being examined.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

from .cisd import CisdResult, watch_cisd
from .config import Profile, Settings
from .data import resample_ohlc, _TF_LENGTH
from .levels import PRIORITY, KeyLevel, find_fvgs, find_morning_star_obs, find_order_blocks, swing_levels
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
    rr: float                   # reward:risk after spread (= settings.tp_r by construction)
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
    model: str = "classic"
    room: float | None = None                # price the take-profit had to fit inside (CRT target)
    crt_time: pd.Timestamp | None = None     # open time of the CRT range candle (C1)
    crt_high: float | None = None
    crt_low: float | None = None
    # POI on the entry timeframe that the entry uses (Techriz: limit orders go on a POI, never on the
    # HTF key level): 'cisd_ob' = the CISD block (liquidity-seeking candle open .. sweep extreme),
    # 'ltf_fvg' = an unmitigated entry-timeframe FVG in the confirmation leg.
    poi_kind: str | None = None
    poi_top: float | None = None
    poi_bottom: float | None = None
    eq: float | None = None                  # equilibrium of the dealing range the key level was checked against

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
    open_watch: dict | None     # a CISD watch still waiting at the end of the data (a "forming" setup)


def _ns(col: pd.Series) -> np.ndarray:
    return col.dt.tz_convert(None).to_numpy()


def _t64(ts: pd.Timestamp) -> np.datetime64:
    return ts.tz_convert(None).to_datetime64()


def _first_index(mask_from: int, values: np.ndarray, cmp, stop: int | None = None) -> int:
    end = len(values) if stop is None else min(stop, len(values))
    if mask_from >= end:
        return len(values)
    hit = cmp(values[mask_from:end])
    return mask_from + int(hit.argmax()) if hit.any() else len(values)


def rr_after_spread(direction: int, entry: float, sl: float, tp: float, spread: float) -> float:
    if direction == 1:
        risk, reward = entry + spread - sl, tp - (entry + spread)
    else:
        risk, reward = sl + spread - entry, entry - (tp + spread)
    return reward / risk if risk > 0 else -np.inf


def fixed_r_target(direction: int, entry: float, sl: float, r: float, spread: float) -> tuple[float, float]:
    """Take-profit that pays exactly ``r`` R after spread, and the risk (price units). Risk <= 0 = invalid."""
    if direction == 1:
        risk = entry + spread - sl
        return entry + spread + r * risk, risk
    risk = sl + spread - entry
    return entry - r * risk - spread, risk


@dataclass
class _Ctx:
    profile: Profile
    s: Settings
    spread: float
    pip: float
    htf: pd.DataFrame
    ltf: pd.DataFrame
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray
    c: np.ndarray
    ltf_open: pd.DatetimeIndex
    ct: pd.Series
    n: int
    levels: list[KeyLevel]
    lv_tap: list[int]               # first LTF bar trading into each level after it is known
    htf_swings: list[Swing]
    htf_bias: np.ndarray
    hb_bias: np.ndarray
    htf_ct: np.ndarray
    bias_ct: np.ndarray
    taken: dict[int, int]
    sub_hi: tuple
    sub_lo: tuple
    ltf_fvgs: list[KeyLevel]

    def bias_at(self, ct_arr, arr, t) -> int:
        i = int(np.searchsorted(ct_arr, _t64(t), "right")) - 1
        return int(arr[i]) if i >= 0 else 0


def _prepare(base: pd.DataFrame, profile: Profile, s: Settings, pip: float, spread_pips: float) -> _Ctx:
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
    if s.use_morning_star:
        levels += find_morning_star_obs(htf)
    if s.use_swing_levels:
        levels += swing_levels(htf_swings)

    o, h, l, c = (ltf[k].to_numpy() for k in ("open", "high", "low", "close"))
    ltf_open = ltf.index
    n = len(ltf)

    lv_tap = []
    for lv in levels:
        k0 = int(ltf_open.searchsorted(lv.known_at, "left"))
        if lv.direction == 1:
            lv_tap.append(_first_index(k0, l, lambda x, t=lv.top: x <= t))
        else:
            lv_tap.append(_first_index(k0, h, lambda x, b=lv.bottom: x >= b))

    taken: dict[int, int] = {}
    for idx, sw in enumerate(htf_swings):
        k0 = int(ltf_open.searchsorted(sw.known_at, "left"))
        if sw.kind == "high":
            taken[idx] = _first_index(k0, h, lambda x, p=sw.price: x > p)
        else:
            taken[idx] = _first_index(k0, l, lambda x, p=sw.price: x < p)

    empty = (np.array([], int), np.array([], int), np.array([]))
    ltf_sw = find_swings(ltf, 1, 1)
    sub_hi = tuple(np.array(v) for v in zip(*[(w.i, w.i + 1, w.price) for w in ltf_sw if w.kind == "high"])) or empty
    sub_lo = tuple(np.array(v) for v in zip(*[(w.i, w.i + 1, w.price) for w in ltf_sw if w.kind == "low"])) or empty

    return _Ctx(profile, s, spread_pips * pip, pip, htf, ltf, o, h, l, c, ltf_open, ltf["close_time"], n,
                levels, lv_tap, htf_swings, htf_bias, hb_bias, _ns(htf["close_time"]),
                _ns(bias_df["close_time"]), taken, sub_hi, sub_lo, find_fvgs(ltf, s.fvg_rejection_ratio))


def generate_signals(base: pd.DataFrame, profile: Profile, settings: Settings,
                     pip: float, spread_pips: float) -> EngineResult:
    ctx = _prepare(base, profile, settings, pip, spread_pips)
    if settings.model == "classic":
        return _classic(ctx)
    if settings.model == "crt":
        return _crt(ctx)
    raise ValueError(f"unknown model {settings.model!r}")


def _watch(ctx: _Ctx, k: int, d: int, bottom: float, top: float) -> CisdResult:
    return watch_cisd(ctx.o, ctx.h, ctx.l, ctx.c, start=k, direction=d, level_bottom=bottom, level_top=top,
                      sub=ctx.sub_hi if d == 1 else ctx.sub_lo, settings=ctx.s)


def _open_watch(ctx: _Ctx, res: CisdResult, d: int, lv: KeyLevel | None, k: int, **extra) -> dict:
    lsc = res.lsc_idx
    if ctx.s.cisd_trigger == "open":
        trig = ctx.o[lsc]
    else:
        trig = ctx.h[lsc] if d == 1 else ctx.l[lsc]
    return {"profile": ctx.profile.name, "direction": d, "level_kind": lv.kind if lv else "crt",
            "level_bottom": lv.bottom if lv else None, "level_top": lv.top if lv else None,
            "tap_time": ctx.ltf_open[k], "lsc_time": ctx.ltf_open[lsc], "sweep": res.extreme,
            "confirm_close_beyond": float(trig), "cisd_tf": ctx.profile.cisd_tf,
            "poi_top": float(max(ctx.o[lsc], res.extreme)), "poi_bottom": float(min(ctx.o[lsc], res.extreme)),
            **extra}


# --------------------------------------------------------------------------------------------------
# CRT model
# --------------------------------------------------------------------------------------------------

def _crt(ctx: _Ctx) -> EngineResult:
    s, htf, n = ctx.s, ctx.htf, ctx.n
    H, L, C = (htf[k].to_numpy() for k in ("high", "low", "close"))
    hstart = ctx.ltf_open.searchsorted(htf.index, "left")
    hend = ctx.ltf_open.searchsorted(htf["close_time"], "left")   # exclusive
    last_close = ctx.ct.iloc[-1] if n else None

    # Fresh levels grouped by the key-timeframe candle in which they are first traded into.
    by_candle: dict[int, list[int]] = {}
    for li, k in enumerate(ctx.lv_tap):
        if k < n:
            m = int(htf.index.searchsorted(ctx.ltf_open[k], "right")) - 1
            by_candle.setdefault(m, []).append(li)

    signals: list[Signal] = []
    rejected: list[Rejected] = []
    open_watch = None
    busy_until = -1
    name = ctx.profile.name

    for m in range(1, len(htf)):
        a, b = int(hstart[m]), int(hend[m])
        if a >= n:
            break
        c1h, c1l = float(H[m - 1]), float(L[m - 1])
        c2_complete = htf["close_time"].iloc[m] <= last_close
        crt_info = dict(crt_time=htf.index[m - 1], crt_high=c1h, crt_low=c1l)
        tried: set = set()
        while True:
            lo = max(a, busy_until + 1)
            if lo >= b or lo >= n:
                break
            best = _next_crt_tap(ctx, m, lo, b, c1h, c1l, by_candle, tried)
            if best is None:
                break
            k, _, d, li = best
            tried.add((d, li))
            lv = ctx.levels[li] if li is not None else None
            kind = lv.kind if lv else "crt"
            t_open = ctx.ltf_open[k]
            if s.bias_mode == "structure_too" and ctx.bias_at(ctx.htf_ct, ctx.htf_bias, t_open) != d:
                rejected.append(Rejected(name, t_open, d, kind, "against_structure"))
                continue
            eq = None
            if s.crt_premium_discount and lv is not None:
                upto = int(np.searchsorted(ctx.htf_ct, _t64(t_open), "right")) - 1
                rng = dealing_range(htf, ctx.htf_swings, d, upto, known_by=t_open) if upto >= 0 else None
                if rng is not None:
                    eq = (rng[0] + rng[1]) / 2
                    if (d == -1 and lv.mid < eq) or (d == 1 and lv.mid > eq):
                        rejected.append(Rejected(name, t_open, d, kind,
                                                 "not_in_premium" if d == -1 else "not_in_discount"))
                        continue
            bottom = lv.bottom if lv else -np.inf
            top = lv.top if lv else np.inf
            # A swing point has no far side to close through; the CRT invalidation (C2 closing beyond
            # C1) and the watch's time limit cover it. FVG/OB zones are broken by a close through them.
            zone = lv is not None and lv.kind != "swing"
            res = _watch(ctx, k, d, bottom if zone else -np.inf, top if zone else np.inf)
            c2_closed_out = c2_complete and ((C[m] > c1h) if d == -1 else (C[m] < c1l))
            reached_c2_close = (res.confirm_idx if res.ok else res.end_idx) >= b
            if c2_closed_out and reached_c2_close:
                # C2 closed beyond the swept side before the CISD: a breakout, not a turtle soup.
                rejected.append(Rejected(name, t_open, d, kind, "crt_closed_outside"))
                busy_until = max(busy_until, b - 1)
                continue
            busy_until = max(busy_until, res.end_idx)
            if not res.ok:
                if res.reason == "pending":
                    open_watch = _open_watch(ctx, res, d, lv, k, crt_target=c1l if d == -1 else c1h,
                                             eq=eq, **crt_info)
                else:
                    rejected.append(Rejected(name, t_open, d, kind, res.reason))
                continue
            room = c1l if d == -1 else c1h
            swept = c1h if d == -1 else c1l
            sig = _plan_trade(ctx, res, d, k, kind, lv.meta.get("fvg_type", lv.kind) if lv else "crt",
                              bottom if lv else swept, top if lv else swept, room, rejected,
                              model="crt", eq=eq, **crt_info)
            if sig is not None:
                signals.append(sig)

    return EngineResult(signals, rejected, open_watch)


def _next_crt_tap(ctx: _Ctx, m: int, lo: int, b: int, c1h: float, c1l: float,
                  by_candle: dict[int, list[int]], tried: set):
    """Earliest lower-timeframe bar in C2 (bars lo..b-1) that sweeps C1 into a fresh key level.
    Returns (bar, priority, direction, level index or None) or None."""
    best = None
    for d in (1, -1):
        if ctx.s.crt_require_key_level:
            for li in by_candle.get(m, []):
                lv = ctx.levels[li]
                if lv.direction != d or (d, li) in tried:
                    continue
                if (d == -1 and lv.top < c1h) or (d == 1 and lv.bottom > c1l):
                    continue     # level does not lie beyond the swept side of C1
                start = max(lo, ctx.lv_tap[li])
                if d == -1:
                    p = max(lv.bottom, c1h)
                    k = _first_index(start, ctx.h, lambda x, p=p: (x >= p) & (x > c1h), b)
                else:
                    p = min(lv.top, c1l)
                    k = _first_index(start, ctx.l, lambda x, p=p: (x <= p) & (x < c1l), b)
                if k < b:
                    cand = (k, PRIORITY[lv.kind], d, li)
                    best = cand if best is None or cand[:3] < best[:3] else best
        elif (d, None) not in tried:
            if d == -1:
                k = _first_index(lo, ctx.h, lambda x: x > c1h, b)
            else:
                k = _first_index(lo, ctx.l, lambda x: x < c1l, b)
            if k < b:
                cand = (k, 9, d, None)
                best = cand if best is None or cand[:3] < best[:3] else best
    return best


# --------------------------------------------------------------------------------------------------
# Classic model (key-level tap + structure bias), kept for comparison
# --------------------------------------------------------------------------------------------------

def _classic(ctx: _Ctx) -> EngineResult:
    s, htf = ctx.s, ctx.htf
    touched: dict[int, list[KeyLevel]] = {}
    for lv, k in zip(ctx.levels, ctx.lv_tap):
        if k < ctx.n:
            touched.setdefault(k, []).append(lv)

    signals: list[Signal] = []
    rejected: list[Rejected] = []
    open_watch = None
    busy_until = -1
    name = ctx.profile.name

    for k in sorted(touched):
        t_open = ctx.ltf_open[k]
        cands = sorted(touched[k], key=lambda x: PRIORITY[x.kind])
        if k <= busy_until:
            for lv in cands:
                rejected.append(Rejected(name, t_open, lv.direction, lv.kind, "busy_watching"))
            continue
        b = ctx.bias_at(ctx.htf_ct, ctx.htf_bias, t_open)
        bb = ctx.bias_at(ctx.bias_ct, ctx.hb_bias, t_open)
        for lv in cands:
            if b == 0 or lv.direction != b:
                rejected.append(Rejected(name, t_open, lv.direction, lv.kind, "against_bias"))
                continue
            if s.require_bias_agreement and bb != b:
                rejected.append(Rejected(name, t_open, lv.direction, lv.kind, "bias_tf_disagrees"))
                continue
            if s.use_premium_discount:
                upto = int(np.searchsorted(ctx.htf_ct, _t64(t_open), "right")) - 1
                rng = dealing_range(htf, ctx.htf_swings, lv.direction, upto, known_by=t_open) if upto >= 0 else None
                if rng is None:
                    rejected.append(Rejected(name, t_open, lv.direction, lv.kind, "no_dealing_range"))
                    continue
                eq = (rng[0] + rng[1]) / 2
                if (lv.direction == 1 and lv.mid > eq) or (lv.direction == -1 and lv.mid < eq):
                    rejected.append(Rejected(name, t_open, lv.direction, lv.kind,
                                             "not_in_discount" if lv.direction == 1 else "not_in_premium"))
                    continue

            res = _watch(ctx, k, lv.direction, lv.bottom, lv.top)
            busy_until = res.end_idx
            if not res.ok:
                if res.reason == "pending":
                    open_watch = _open_watch(ctx, res, lv.direction, lv, k)
                else:
                    rejected.append(Rejected(name, t_open, lv.direction, lv.kind, res.reason))
                break
            room = _nearest_swing_target(ctx, lv.direction, res.confirm_idx)
            if room is None:
                rejected.append(Rejected(name, ctx.ct.iloc[res.confirm_idx], lv.direction, lv.kind, "no_target"))
                break
            sig = _plan_trade(ctx, res, lv.direction, k, lv.kind, lv.meta.get("fvg_type", lv.kind),
                              lv.bottom, lv.top, room, rejected, model="classic")
            if sig is not None:
                signals.append(sig)
            break

    return EngineResult(signals, rejected, open_watch)


def _nearest_swing_target(ctx: _Ctx, d: int, j: int) -> float | None:
    t_sig = ctx.ct.iloc[j]
    price = ctx.c[j]
    want = "high" if d == 1 else "low"
    targets = []
    for idx, sw in enumerate(ctx.htf_swings):
        if sw.kind != want or sw.known_at > t_sig or ctx.taken[idx] <= j:
            continue
        if ctx.s.target_term == "intermediate" and (sw.term != "intermediate" or sw.term_known_at > t_sig):
            continue
        if (sw.price - price) * d > 0:
            targets.append(sw.price)
    if not targets:
        return None
    return min(targets) if d == 1 else max(targets)


# --------------------------------------------------------------------------------------------------
# Trade plan: stop beyond the sweep, take-profit at exactly tp_r R, and it must fit before ``room``
# --------------------------------------------------------------------------------------------------

def _plan_trade(ctx: _Ctx, res: CisdResult, d: int, k: int, level_kind: str, level_type: str,
                level_bottom: float, level_top: float, room: float, rejected: list[Rejected],
                **extra) -> Signal | None:
    s, o, l, h, c = ctx.s, ctx.o, ctx.l, ctx.h, ctx.c
    j = res.confirm_idx
    t_sig = ctx.ct.iloc[j]
    name = ctx.profile.name

    def reject(reason: str, detail: str = "") -> None:
        rejected.append(Rejected(name, t_sig, d, level_kind, reason, detail))

    if s.sessions and not any(a <= t_sig.hour < b for a, b in s.sessions):
        reject("outside_session")
        return None

    sl = res.extreme - d * s.sl_buffer_pips * ctx.pip
    price = c[j]
    common = dict(profile=name, direction=d, time=t_sig, sl=float(sl), level_kind=level_kind,
                  level_type=level_type, level_bottom=float(level_bottom), level_top=float(level_top),
                  tap_time=ctx.ltf_open[k], trigger=res.trigger, lsc_time=ctx.ltf_open[res.lsc_idx],
                  sweep_time=ctx.ltf_open[res.extreme_idx], sweep=float(res.extreme), room=float(room), **extra)

    def fits(e: float) -> tuple[bool, float]:
        tp, risk = fixed_r_target(d, e, sl, s.tp_r, ctx.spread)
        return risk > 0 and (room - tp) * d >= 0, tp

    lsc = res.lsc_idx
    cisd_ob = dict(poi_kind="cisd_ob", poi_top=float(max(o[lsc], res.extreme)),
                   poi_bottom=float(min(o[lsc], res.extreme)))
    ok, tp = fits(price)
    if ok:
        return Signal(entry_type="market", entry=float(price), tp=float(tp), rr=float(s.tp_r),
                      **cisd_ob, **common)
    if not s.allow_refined_entry:
        reject("no_room_for_3r")
        return None

    # Refined entries inside the confirmation leg: LTF FVGs formed after the sweep and not yet traded
    # back into, or the LSC's open (Techriz: mark the order block from the open). Smaller risk -> closer TP.
    entries = []
    for g in ctx.ltf_fvgs:
        c3 = g.meta["i"]
        if g.direction != d or not (res.extreme_idx < c3 <= j):
            continue
        edge = g.top if d == 1 else g.bottom
        after = l[c3 + 1:j + 1] if d == 1 else h[c3 + 1:j + 1]
        if len(after) and ((after <= edge).any() if d == 1 else (after >= edge).any()):
            continue
        entries.append((edge, dict(poi_kind="ltf_fvg", poi_top=float(g.top), poi_bottom=float(g.bottom))))
    if (c[lsc] - o[lsc]) * d < 0:
        entries.append((o[lsc], cisd_ob))
    good = []
    for e, poi in entries:
        if (price - e) * d <= 0 or (e - sl) * d <= 0:
            continue
        ok, tp = fits(e)
        if ok:
            good.append((e, tp, poi))
    if not good:
        reject("no_room_for_3r")
        return None
    e, tp, poi = max(good, key=lambda x: x[0] * d)   # the POI price reaches first
    expiry = t_sig + s.limit_expiry_bars * _TF_LENGTH[ctx.profile.cisd_tf]
    return Signal(entry_type="limit", entry=float(e), tp=float(tp), rr=float(s.tp_r), expiry=expiry,
                  **poi, **common)
