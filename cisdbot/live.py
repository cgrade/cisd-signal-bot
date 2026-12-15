"""Live snapshot for the dashboard: run every profile on recent data and write JSON files.

Writes into ``out``:
- ``state.json``: generated time, and per symbol the last price, the current CRT range per profile, the
  structure bias per timeframe, setups that are forming (swept, waiting for the CISD) and recent signals
  with their status (worked out by the same simulator the backtest uses).
- ``candles/<SYMBOL>_<tf>.json``: recent candles for the dashboard charts.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from .backtest import simulate
from .config import INSTRUMENTS, PROFILES, Settings
from .data import resample_ohlc
from .engine import EngineResult, Signal, generate_signals
from .structure import find_swings, structure_bias

CHART_TFS = ("15min", "1h", "4h", "1D", "1W")
CHART_BARS = {"15min": 2000, "1h": 1000, "4h": 600, "1D": 500, "1W": 200}

STATUS = {"tp": "won", "sl": "lost", "open_at_end": "open", "unfilled_at_end": "waiting_fill",
          "expired": "expired", "cancelled_target_first": "cancelled", "skipped_busy": "skipped",
          "no_data": "waiting_fill"}


def complete_bars(base: pd.DataFrame, now: datetime) -> pd.DataFrame:
    """Drop the M15 bar that is still forming."""
    return base[base.index + pd.Timedelta("15min") <= pd.Timestamp(now)]


def _ts(t) -> int | None:
    if t is None or (isinstance(t, float) and math.isnan(t)) or pd.isna(t):
        return None
    return int(pd.Timestamp(t).timestamp())


def _num(x):
    if x is None:
        return None
    x = float(x)
    return None if math.isnan(x) or math.isinf(x) else round(x, 6)


TF_NAME = {"15min": "15m", "1h": "1H", "4h": "4H", "1D": "Daily", "1W": "Weekly"}
KIND_NAME = {"fvg": "FVG", "ob": "order block", "ms_ob": "Morning Star OB"}


def _checks(side: str, level_kind: str, key_tf: str, entry_tf: str, eq: float | None, level_mid: float | None,
            confirmed: bool, confirm_beyond: float | None = None) -> list[dict]:
    """Plain-language validity checklist for the dashboard. ok: True = met, None = pending / not checked."""
    sell = side == "SELL"
    k, e = TF_NAME.get(key_tf, key_tf), TF_NAME.get(entry_tf, entry_tf)
    out = [{"label": f"CRT: {k} candle swept the previous candle's {'high' if sell else 'low'}", "ok": True}]
    if level_kind == "crt":
        out.append({"label": "Key level not required (setting off)", "ok": None})
    else:
        kind = KIND_NAME.get(level_kind) or ("old high" if sell else "old low")
        out.append({"label": f"Price reached a {k} {kind} key level", "ok": True})
    if eq is None or level_mid is None:
        out.append({"label": "Premium/discount: no range yet", "ok": None})
    else:
        zone, where = ("premium", "above") if sell else ("discount", "below")
        ok = level_mid >= eq if sell else level_mid <= eq
        out.append({"label": f"Key level is in {zone} ({where} the 50% line at {eq:g})", "ok": bool(ok)})
    if confirmed:
        out.append({"label": f"CISD confirmed on {e}", "ok": True})
        out.append({"label": "3R take-profit fits inside the CRT range", "ok": True})
    else:
        beyond = f" {'below' if sell else 'above'} {confirm_beyond:g}" if confirm_beyond is not None else ""
        out.append({"label": f"Waiting for a {e} close{beyond} (CISD)", "ok": None})
        out.append({"label": "3R take-profit must fit inside the CRT range", "ok": None})
    return out


def _mid(bottom, top):
    if bottom is None or top is None:
        return None
    return (bottom + top) / 2


def _signal_row(symbol: str, sig: Signal, trade: dict | None) -> dict:
    prof = PROFILES[sig.profile]
    side = "BUY" if sig.direction == 1 else "SELL"
    status = STATUS.get(trade["outcome"], trade["outcome"]) if trade else "waiting_fill"
    return {
        "id": f"{symbol}|{sig.profile}|{sig.time.isoformat()}|{sig.direction}",
        "symbol": symbol, "profile": sig.profile, "side": side,
        "time": _ts(sig.time), "entry_type": sig.entry_type, "entry": _num(sig.entry), "sl": _num(sig.sl),
        "tp": _num(sig.tp), "rr": sig.rr, "level_kind": sig.level_kind, "level_bottom": _num(sig.level_bottom),
        "level_top": _num(sig.level_top), "tap_time": _ts(sig.tap_time), "lsc_time": _ts(sig.lsc_time),
        "sweep": _num(sig.sweep), "expiry": _ts(sig.expiry), "crt_time": _ts(sig.crt_time),
        "crt_high": _num(sig.crt_high), "crt_low": _num(sig.crt_low), "status": status,
        "fill": _num(trade.get("fill")) if trade else None, "fill_time": _ts(trade.get("fill_time")) if trade else None,
        "exit": _num(trade.get("exit")) if trade else None, "exit_time": _ts(trade.get("exit_time")) if trade else None,
        "r": _num(trade.get("r")) if trade else None,
        "level_type": sig.level_type, "poi_kind": sig.poi_kind, "poi_top": _num(sig.poi_top),
        "poi_bottom": _num(sig.poi_bottom), "eq": _num(sig.eq), "key_tf": prof.key_tf, "entry_tf": prof.cisd_tf,
        "model": sig.model,
        "checks": _checks(side, sig.level_kind, prof.key_tf, prof.cisd_tf, sig.eq,
                          _mid(sig.level_bottom, sig.level_top), True),
    }


def _crt_now(base: pd.DataFrame, tf: str) -> dict | None:
    """C1 = last closed candle, C2 = the candle forming now, and which side of C1 it has swept."""
    df = resample_ohlc(base, tf)
    if len(df) < 2:
        return None
    c1, c2 = df.iloc[-2], df.iloc[-1]
    swept = [side for side, hit in (("high", c2["high"] > c1["high"]), ("low", c2["low"] < c1["low"])) if hit]
    lean = {("high",): "SELL", ("low",): "BUY"}.get(tuple(swept))
    return {"tf": tf, "c1_time": _ts(df.index[-2]), "c1_high": _num(c1["high"]), "c1_low": _num(c1["low"]),
            "c1_mid": _num((c1["high"] + c1["low"]) / 2), "c2_time": _ts(df.index[-1]),
            "c2_high": _num(c2["high"]), "c2_low": _num(c2["low"]), "swept": swept, "lean": lean}


def _structure(base: pd.DataFrame, tf: str, s: Settings) -> int:
    df = resample_ohlc(base, tf)
    if len(df) < 5:
        return 0
    bias, _ = structure_bias(df, find_swings(df, s.swing_left, s.swing_right))
    return int(bias[-1])


def symbol_state(symbol: str, base: pd.DataFrame, profiles: list[str], s: Settings, now: datetime,
                 history_days: int = 30) -> tuple[dict, list[dict]]:
    inst = INSTRUMENTS[symbol]
    spread = inst.spread_pips * inst.pip
    since = pd.Timestamp(now) - pd.Timedelta(days=history_days)
    signals, forming, crt = [], [], []
    for name in profiles:
        prof = PROFILES[name]
        res: EngineResult = generate_signals(base, prof, s, inst.pip, inst.spread_pips)
        trades = simulate(res.signals, base, s, spread)
        recs = trades.to_dict("records") if len(trades) else []
        by_time = {(r["time"], r["direction"]): r for r in recs}
        for sig in res.signals:
            if sig.time >= since:
                signals.append(_signal_row(symbol, sig, by_time.get((sig.time, sig.direction))))
        if res.open_watch:
            w = res.open_watch
            side = "BUY" if w["direction"] == 1 else "SELL"
            forming.append({"symbol": symbol, "profile": name, "side": side,
                            "level_kind": w["level_kind"], "level_bottom": _num(w.get("level_bottom")),
                            "level_top": _num(w.get("level_top")), "tap_time": _ts(w["tap_time"]),
                            "lsc_time": _ts(w["lsc_time"]), "sweep": _num(w["sweep"]),
                            "confirm_close_beyond": _num(w["confirm_close_beyond"]), "cisd_tf": w["cisd_tf"],
                            "crt_time": _ts(w.get("crt_time")), "crt_high": _num(w.get("crt_high")),
                            "crt_low": _num(w.get("crt_low")), "crt_target": _num(w.get("crt_target")),
                            "poi_top": _num(w.get("poi_top")), "poi_bottom": _num(w.get("poi_bottom")),
                            "eq": _num(w.get("eq")), "key_tf": prof.key_tf, "entry_tf": prof.cisd_tf,
                            "checks": _checks(side, w["level_kind"], prof.key_tf, prof.cisd_tf, w.get("eq"),
                                              _mid(w.get("level_bottom"), w.get("level_top")), False,
                                              w["confirm_close_beyond"])})
        c = _crt_now(base, prof.key_tf)
        if c:
            crt.append({"profile": name, "entry_tf": prof.cisd_tf, **c})
    state = {
        "symbol": symbol, "pip": inst.pip, "last_bar": _ts(base.index[-1]), "price": _num(base["close"].iloc[-1]),
        "structure": {tf: _structure(base, tf, s) for tf in ("4h", "1D", "1W")},
        "crt": crt, "forming": forming, "signals": sorted(signals, key=lambda x: x["time"], reverse=True),
    }
    return state, signals


def candles_json(base: pd.DataFrame, tf: str, bars: int | None = None) -> list[list]:
    df = base if tf == "15min" else resample_ohlc(base, tf)
    df = df.tail(bars or CHART_BARS[tf])
    return [[_ts(t), _num(o), _num(h), _num(l), _num(c)]
            for t, o, h, l, c in zip(df.index, df["open"], df["high"], df["low"], df["close"])]


def write_snapshot(out: Path, data: dict[str, pd.DataFrame], profiles: list[str], s: Settings,
                   now: datetime) -> dict:
    out = Path(out)
    (out / "candles").mkdir(parents=True, exist_ok=True)
    symbols = []
    for sym, base in data.items():
        if base is None or len(base) == 0:
            symbols.append({"symbol": sym, "error": "no data"})
            continue
        st, _ = symbol_state(sym, base, profiles, s, now)
        symbols.append(st)
        for tf in CHART_TFS:
            (out / "candles" / f"{sym}_{tf}.json").write_text(json.dumps(candles_json(base, tf)))
    state = {"generated_at": int(now.timestamp()), "profiles": profiles,
             "settings": {"model": s.model, "tp_r": s.tp_r, "crt_require_key_level": s.crt_require_key_level,
                          "bias_mode": s.bias_mode, "crt_premium_discount": s.crt_premium_discount},
             "symbols": symbols}
    (out / "state.json").write_text(json.dumps(state, indent=1))
    return state


def new_signal_ids(state: dict, sent: set[str], window_minutes: int, now: datetime) -> list[dict]:
    """Signals confirmed recently and not alerted before (for Telegram)."""
    cutoff = now.timestamp() - window_minutes * 60
    fresh = []
    for st in state["symbols"]:
        for sg in st.get("signals", []):
            if sg["time"] >= cutoff and sg["id"] not in sent:
                fresh.append(sg)
    return fresh
