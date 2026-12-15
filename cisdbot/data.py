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


def _read_table(path: str | Path, **kw) -> pd.DataFrame:
    """Read a delimited text file (comma, tab or semicolon), plain or zipped, in UTF-8 or UTF-16.

    MetaTrader exports may be UTF-16 with a byte-order mark; we detect the BOM instead of assuming.
    """
    import io
    import zipfile

    data = Path(path).read_bytes()
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = [n for n in z.namelist() if not n.endswith("/")]
            if len(names) != 1:
                raise ValueError(f"{path}: the zip must hold exactly one file, found {names}")
            data = z.read(names[0])
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16")
    else:
        text = data.decode("utf-8-sig")
    return pd.read_csv(io.StringIO(text), sep=None, engine="python", **kw)


def load_csv(path: str | Path, server_tz: str = "auto") -> pd.DataFrame:
    """Load OHLC bars from CSV.

    Accepts a 'time'/'timestamp'/'datetime' column (UTC unless it carries an offset), or a MetaTrader 5
    export with separate <DATE> and <TIME> columns. MT5 files are passed to :func:`load_mt5_csv`, which
    converts broker server time to UTC; its report is kept in ``df.attrs["mt5"]``.
    """
    raw = _read_table(path, nrows=1)
    cols = {c.lower().strip("<>") for c in raw.columns}
    if {"date", "time"} <= cols:
        df, info = load_mt5_csv(path, server_tz=server_tz)
        df.attrs["mt5"] = info
        return df
    raw = _read_table(path)
    cols = {c.lower().strip("<>"): c for c in raw.columns}
    name = next((cols[k] for k in ("time", "timestamp", "datetime", "date") if k in cols), None)
    if name is None:
        raise ValueError("CSV needs a time/timestamp/datetime column")
    ts = pd.to_datetime(raw[name], utc=True)
    frame = make_frame(
        ts, raw[cols["open"]], raw[cols["high"]], raw[cols["low"]], raw[cols["close"]]
    )
    frame = frame[~frame.index.duplicated(keep="last")].sort_index()
    return frame


# ---- MetaTrader 5 exports ---------------------------------------------------------------------
# MT5: Symbols (Ctrl+U) -> Bars -> pick symbol + timeframe + dates -> Request -> Export Bars.
# Columns <DATE> <TIME> <OPEN> <HIGH> <LOW> <CLOSE> <TICKVOL> <VOL> <SPREAD>, tab separated, time = bar
# open in the BROKER'S SERVER TIME, spread in points. Prices are Bid.

MT5_SERVER_TZS = ("ny+7", "utc+0", "utc+2", "utc+3", "utc+1")
_WEEK_GAP = pd.Timedelta(hours=40)


def _server_to_utc(naive: pd.DatetimeIndex, tz: str) -> pd.DatetimeIndex:
    """Convert naive broker server times to UTC.

    ``ny+7``: New York time + 7h, i.e. UTC+2 in winter / UTC+3 in summer (the common "New York close"
    server clock, where every day starts at 00:00 = 17:00 New York). ``utc+N`` / ``utc-N``: fixed offset.
    """
    tz = tz.lower().replace(" ", "")
    if tz == "ny+7":
        local = (naive - _SHIFT).tz_localize(NY, ambiguous=True, nonexistent="shift_forward")
        return local.tz_convert("UTC")
    if tz.startswith("utc") and (len(tz) == 3 or tz[3] in "+-"):
        hours = float(tz[3:] or 0)
        return (naive - pd.Timedelta(hours=hours)).tz_localize("UTC")
    raise ValueError(f"unknown server_tz {tz!r}; use 'auto', 'ny+7' or a fixed offset like 'utc+2'")


def detect_server_tz(naive: pd.DatetimeIndex) -> tuple[str, float, int]:
    """Guess the server clock from the weekly open: the first bar after each weekend gap should be
    Sunday 17:xx New York. Returns (best candidate, share of week opens it explains, weeks seen)."""
    naive = naive.sort_values()
    gaps = naive[1:] - naive[:-1]
    opens = naive[1:][gaps >= _WEEK_GAP]
    if len(opens) < 2:
        return "", 0.0, len(opens)
    best, best_score = "", -1.0
    for tz in MT5_SERVER_TZS:
        ny = _server_to_utc(pd.DatetimeIndex(opens), tz).tz_convert(NY)
        score = float(((ny.day_of_week == 6) & (ny.hour == 17)).mean())
        if score > best_score + 1e-9:
            best, best_score = tz, score
    return best, best_score, len(opens)


def load_mt5_csv(path: str | Path, server_tz: str = "auto", point: float | None = None,
                 min_score: float = 0.8) -> tuple[pd.DataFrame, dict]:
    """Load a MetaTrader 5 bar export as UTC M15 bars.

    * server time -> UTC: ``server_tz='auto'`` detects the clock from the weekly opens (needs at least
      two weekends); pass e.g. ``'ny+7'`` or ``'utc+2'`` to set it.
    * bars shorter than 15 minutes (M1, M5) are built into M15 bars; longer bars are refused because
      the strategy needs M15 entries.
    * the SPREAD column (points) becomes a ``spread`` column in price units, so the backtest can charge
      the broker's recorded spread per bar. ``point`` defaults to 10**-(decimals in the price column).
    """
    raw = _read_table(path, dtype=str)
    cols = {c.lower().strip("<>"): c for c in raw.columns}
    for need in ("date", "time", "open", "high", "low", "close"):
        if need not in cols:
            raise ValueError(f"MT5 export is missing the <{need.upper()}> column")
    stamp = raw[cols["date"]].str.strip() + " " + raw[cols["time"]].str.strip()
    naive = pd.DatetimeIndex(pd.to_datetime(stamp, format="mixed", yearfirst=True))

    score, weeks = None, None
    if server_tz == "auto":
        server_tz, score, weeks = detect_server_tz(naive)
        if weeks < 2:
            raise ValueError("cannot detect the broker's server clock: the file covers fewer than two "
                             "weekends. Pass server_tz (e.g. --server-tz ny+7 or --server-tz utc+2).")
        if score < min_score:
            raise ValueError(f"cannot detect the broker's server clock (best guess {server_tz} explains "
                             f"only {score:.0%} of {weeks} weekly opens). Pass server_tz, e.g. "
                             "--server-tz ny+7 or --server-tz utc+2.")
    utc = _server_to_utc(naive, server_tz)

    if point is None:
        dec = raw[cols["open"]].str.strip().str.partition(".")[2].str.len()
        digits = int(dec.max()) if len(dec) else 5
        point = 10.0 ** -digits
    num = {k: pd.to_numeric(raw[cols[k]]).to_numpy(float) for k in ("open", "high", "low", "close")}
    df = make_frame(utc, num["open"], num["high"], num["low"], num["close"])
    if "spread" in cols:
        df["spread"] = pd.to_numeric(raw[cols["spread"]]).to_numpy(float) * point
    df = df[~df.index.duplicated(keep="last")].sort_index()

    steps = pd.Series(df.index[1:] - df.index[:-1])
    steps = steps[steps <= pd.Timedelta("1h")]
    minutes = int(steps.mode().iloc[0].total_seconds() // 60) if len(steps) else 15
    if minutes > 15:
        raise ValueError(f"MT5 export has {minutes}-minute bars; export M15 or shorter (M1/M5/M15).")
    if minutes < 15:
        if 15 % minutes:
            raise ValueError(f"cannot build M15 bars from {minutes}-minute bars")
        agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
        if "spread" in df:
            agg["spread"] = "max"          # conservative: the widest spread seen inside the 15 minutes
        df = df.groupby(df.index.floor("15min")).agg(agg)
        df.index.name = None

    info = {"server_tz": server_tz, "detect_score": score, "weeks_checked": weeks, "point": point,
            "source_minutes": minutes, "bars": int(len(df)),
            "median_spread": float(df["spread"].median()) if "spread" in df and len(df) else None}
    return df, info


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
