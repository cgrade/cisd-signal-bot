import numpy as np
import pandas as pd

from cisdbot.data import resample_ohlc, make_frame


def m15(start: str, periods: int) -> pd.DataFrame:
    idx = pd.date_range(start, periods=periods, freq="15min", tz="UTC")
    price = np.arange(periods, dtype=float)
    return make_frame(idx, price, price + 0.5, price - 0.5, price + 0.25)


def test_h4_bars_open_at_17_ny_winter_and_summer():
    winter = resample_ohlc(m15("2026-01-13 20:00", 4 * 24), "4h")   # EST = UTC-5
    assert pd.Timestamp("2026-01-13 22:00", tz="UTC") in winter.index
    assert all(ts.hour in (2, 6, 10, 14, 18, 22) for ts in winter.index)
    summer = resample_ohlc(m15("2026-07-14 20:00", 4 * 24), "4h")   # EDT = UTC-4
    assert all(ts.hour in (1, 5, 9, 13, 17, 21) for ts in summer.index)


def test_close_time_is_next_boundary_and_values_aggregate():
    df = m15("2026-01-13 22:00", 16)
    h4 = resample_ohlc(df, "4h")
    first = h4.iloc[0]
    assert h4.index[0] == pd.Timestamp("2026-01-13 22:00", tz="UTC")
    assert first["close_time"] == pd.Timestamp("2026-01-14 02:00", tz="UTC")
    assert first["open"] == df["open"].iloc[0]
    assert first["high"] == df["high"].iloc[:16].max()
    assert first["close"] == df["close"].iloc[15]


def test_daily_and_weekly_boundaries_follow_new_york_close():
    df = m15("2026-03-05 00:00", 4 * 24 * 10)  # spans the 2026-03-08 US DST change
    d1 = resample_ohlc(df, "1D")
    assert pd.Timestamp("2026-03-05 22:00", tz="UTC") in d1.index      # before DST: 17:00 EST
    assert pd.Timestamp("2026-03-09 21:00", tz="UTC") in d1.index      # after DST: 17:00 EDT
    w1 = resample_ohlc(df, "1W")
    # week opening Sunday 2026-03-08 17:00 New York (EDT) = 21:00 UTC
    assert pd.Timestamp("2026-03-08 21:00", tz="UTC") in w1.index
    assert (w1["close_time"] - w1.index).max() <= pd.Timedelta(days=7)


def test_m15_passthrough_adds_close_time():
    df = m15("2026-01-13 22:00", 4)
    out = resample_ohlc(df, "15min")
    assert len(out) == 4
    assert (out["close_time"] - out.index == pd.Timedelta("15min")).all()
