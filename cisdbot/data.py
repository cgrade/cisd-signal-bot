"""Price data: loading, downloading and building higher-timeframe candles.

Candles use the forex day: days and H4 blocks start at 17:00 New York time and the week starts
Sunday 17:00 New York. Index = candle open time (UTC). Column ``close_time`` = the moment the candle
is complete; nothing may use a candle before its close_time.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

NY = "America/New_York"
_SHIFT = pd.Timedelta(hours=7)  # 17:00 New York -> 00:00 on the shifted clock
_TF_LENGTH = {
    "15min": pd.Timedelta("15min"),
    "1h": pd.Timedelta("1h"),
    "4h": pd.Timedelta("4h"),
    "1D": pd.Timedelta("1D"),
    "1W": pd.Timedelta("7D"),
}


def make_frame(index, open_, high, low, close) -> pd.DataFrame:
    """Build an OHLC frame with a UTC index (helper for tests and loaders)."""
    idx = pd.DatetimeIndex(index)
    idx = idx.tz_localize("UTC") if idx.tz is None else idx.tz_convert("UTC")
    cols = {k: np.asarray(v, dtype=float) for k, v in
            (("open", open_), ("high", high), ("low", low), ("close", close))}
    return pd.DataFrame(cols, index=idx)


def resample_ohlc(df: pd.DataFrame, tf: str) -> pd.DataFrame:
    """Aggregate base bars (any intraday size <= tf) into ``tf`` candles on the New York forex clock."""
    if tf not in _TF_LENGTH:
        raise ValueError(f"unsupported timeframe {tf!r}; use one of {list(_TF_LENGTH)}")
    length = _TF_LENGTH[tf]

    wall = df.index.tz_convert(NY).tz_localize(None) + _SHIFT
    if tf == "1W":
        key = wall.normalize() - pd.to_timedelta(wall.day_of_week, unit="D")
    elif tf == "1D":
        key = wall.normalize()
    else:
        key = wall.floor(tf)

    grouped = df[["open", "high", "low", "close"]].groupby(key)
    out = grouped.agg({"open": "first", "high": "max", "low": "min", "close": "last"})

    def to_utc(wall_times: pd.DatetimeIndex) -> pd.DatetimeIndex:
        local = (wall_times - _SHIFT).tz_localize(NY, ambiguous=True, nonexistent="shift_forward")
        return local.tz_convert("UTC")

    labels = pd.DatetimeIndex(out.index)
    out.index = to_utc(labels)
    out.index.name = None
    out["close_time"] = to_utc(labels + length)
    return out


def load_csv(path: str | Path) -> pd.DataFrame:
    """Load OHLC bars from CSV.

    Accepts a 'time'/'timestamp'/'datetime' column (UTC unless it carries an offset) or MT5 exports
    with separate <DATE> and <TIME> columns (MT5 exports are in broker server time -- convert first).
    """
    raw = pd.read_csv(path, sep=None, engine="python")
    cols = {c.lower().strip("<>"): c for c in raw.columns}
    if "date" in cols and "time" in cols:
        ts = pd.to_datetime(raw[cols["date"]].astype(str) + " " + raw[cols["time"]].astype(str))
    else:
        name = next((cols[k] for k in ("time", "timestamp", "datetime", "date") if k in cols), None)
        if name is None:
            raise ValueError("CSV needs a time/timestamp/datetime column")
        ts = pd.to_datetime(raw[name], utc=True)
    frame = make_frame(
        ts, raw[cols["open"]], raw[cols["high"]], raw[cols["low"]], raw[cols["close"]]
    )
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    return frame


def save_csv(df: pd.DataFrame, path: str | Path) -> None:
    out = df[["open", "high", "low", "close"]].copy()
    out.index.name = "time"
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(path)


def fetch_dukascopy(
    dukascopy_code: str,
    start: datetime,
    end: datetime,
    minutes: int = 15,
    chunk_days: int = 30,
) -> pd.DataFrame:
    """Download bid candles from Dukascopy's free feed (no API key), in monthly chunks.

    Uses the third-party ``dukascopy-python`` package, which reads Dukascopy's public chart feed.
    That feed is not an official API and could change.
    """
    import dukascopy_python as dk  # imported lazily: not needed for backtests from CSV

    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    if end.tzinfo is None:
        end = end.replace(tzinfo=timezone.utc)
    frames = []
    cursor = start
    while cursor < end:
        stop = min(cursor + timedelta(days=chunk_days), end)
        candles = dk.fetch_candles(
            dukascopy_code, minutes, dk.TimeUnit.MINUTE, dk.OfferSide.BID, cursor, stop
        )
        part = dk.to_dataframe(candles)
        if len(part):
            frames.append(part[["open", "high", "low", "close"]])
        cursor = stop
    if not frames:
        return make_frame(pd.DatetimeIndex([], tz="UTC"), [], [], [], [])
    df = pd.concat(frames)
    df = df[~df.index.duplicated(keep="last")].sort_index().astype(float)
    # Dukascopy returns flat bars over weekends/holidays; drop bars with no movement and no range.
    flat = (df["high"] == df["low"]) & (df["open"] == df["close"])
    return df[~flat]


def synthetic_m15(start: str = "2022-01-02 22:00", days: int = 365, seed: int = 7,
                  price: float = 1.10, vol: float = 0.00035) -> pd.DataFrame:
    """Random-walk M15 bars with trending regimes. FOR PIPELINE TESTING ONLY -- not market data."""
    rng = np.random.default_rng(seed)
    idx = pd.date_range(start, periods=days * 96, freq="15min", tz="UTC")
    wall = idx.tz_convert(NY)
    # forex is closed Friday 17:00 -> Sunday 17:00 New York
    closed = ((wall.day_of_week == 4) & (wall.hour >= 17)) | (wall.day_of_week == 5) | (
        (wall.day_of_week == 6) & (wall.hour < 17))
    idx = idx[~closed]
    n = len(idx)
    drift = np.repeat(rng.normal(0, vol * 0.12, n // 400 + 1), 400)[:n]
    rets = rng.standard_t(4, n) * vol * 0.7 + drift
    close = price * np.exp(np.cumsum(rets))
    open_ = np.concatenate([[price], close[:-1]])
    wick = np.abs(rng.normal(0, vol * price * 0.8, (2, n)))
    high = np.maximum(open_, close) + wick[0]
    low = np.minimum(open_, close) - wick[1]
    return make_frame(idx, open_, high, low, close)
