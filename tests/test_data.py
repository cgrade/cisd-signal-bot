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


def test_csv_round_trip_keeps_prices(tmp_path):
    from cisdbot.data import load_csv, save_csv
    df = m15("2026-01-13 22:00", 8)
    save_csv(df, tmp_path / "x.csv")
    back = load_csv(tmp_path / "x.csv")
    assert not back.isna().any().any()
    assert (back.index == df.index).all()
    assert (back[["open", "high", "low", "close"]].to_numpy() == df.to_numpy()).all()


def test_load_mt5_export_format(tmp_path):
    from cisdbot.data import load_csv
    p = tmp_path / "mt5.csv"
    p.write_text("<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>\n"
                 "2026.01.13\t22:00:00\t1.1\t1.2\t1.0\t1.15\t10\n"
                 "2026.01.13\t22:15:00\t1.15\t1.25\t1.1\t1.2\t12\n")
    df = load_csv(p, server_tz="utc+0")
    assert len(df) == 2 and df["close"].tolist() == [1.15, 1.2]


# ---- MetaTrader 5 exports (Symbols -> Bars -> Export): broker server time, spread in points ----
import pytest  # noqa: E402

from cisdbot.data import NY, load_mt5_csv, synthetic_m15  # noqa: E402


def to_server(idx: pd.DatetimeIndex, tz: str) -> pd.DatetimeIndex:
    if tz == "ny+7":
        return idx.tz_convert(NY).tz_localize(None) + pd.Timedelta(hours=7)
    return idx.tz_convert("UTC").tz_localize(None) + pd.Timedelta(hours=int(tz[3:] or 0))


def write_mt5(path, df: pd.DataFrame, tz: str, spread_points=12, digits=5, seconds=True):
    st = to_server(df.index, tz)
    fmt = "%Y.%m.%d\t%H:%M:%S" if seconds else "%Y.%m.%d\t%H:%M"
    lines = ["<DATE>\t<TIME>\t<OPEN>\t<HIGH>\t<LOW>\t<CLOSE>\t<TICKVOL>\t<VOL>\t<SPREAD>"]
    sp = spread_points if np.ndim(spread_points) else [spread_points] * len(df)
    for t, o, h, l, c, s in zip(st, df["open"], df["high"], df["low"], df["close"], sp):
        lines.append(f"{t.strftime(fmt)}\t{o:.{digits}f}\t{h:.{digits}f}\t{l:.{digits}f}\t{c:.{digits}f}\t50\t0\t{s}")
    path.write_text("\n".join(lines) + "\n")


@pytest.fixture(scope="module")
def weeks():
    return synthetic_m15(start="2025-10-05 21:00", days=70, seed=3)   # spans the Nov US DST change


@pytest.mark.parametrize("tz", ["ny+7", "utc+2", "utc+0", "utc+3"])
def test_mt5_server_clock_is_detected_and_converted_to_utc(tmp_path, weeks, tz):
    p = tmp_path / "x.csv"
    write_mt5(p, weeks, tz)
    df, info = load_mt5_csv(p)
    assert info["server_tz"] == tz
    assert (df.index == weeks.index).all()
    assert np.allclose(df["close"], weeks["close"].round(5))


def test_mt5_spread_points_become_price_units(tmp_path, weeks):
    p = tmp_path / "x.csv"
    write_mt5(p, weeks.iloc[:500], "ny+7", spread_points=12)
    df, info = load_mt5_csv(p, server_tz="ny+7")
    assert info["point"] == pytest.approx(0.00001)
    assert df["spread"].iloc[0] == pytest.approx(0.00012)
    assert info["median_spread"] == pytest.approx(0.00012)


def test_mt5_m1_export_is_built_into_m15_bars(tmp_path):
    idx = pd.date_range("2026-01-13 22:00", periods=30, freq="1min", tz="UTC")
    px = 1.1 + np.arange(30) * 1e-5
    m1 = make_frame(idx, px, px + 2e-5, px - 2e-5, px + 1e-5)
    p = tmp_path / "m1.csv"
    write_mt5(p, m1, "utc+0", seconds=False)
    df, info = load_mt5_csv(p, server_tz="utc+0")
    assert list(df.index) == [pd.Timestamp("2026-01-13 22:00", tz="UTC"), pd.Timestamp("2026-01-13 22:15", tz="UTC")]
    assert df["open"].iloc[0] == pytest.approx(px[0]) and df["close"].iloc[0] == pytest.approx(px[14] + 1e-5)
    assert df["high"].iloc[1] == pytest.approx(px[29] + 2e-5)
    assert info["source_minutes"] == 1


def test_mt5_bars_longer_than_15_minutes_are_refused(tmp_path):
    idx = pd.date_range("2026-01-13 22:00", periods=10, freq="1h", tz="UTC")
    p = tmp_path / "h1.csv"
    write_mt5(p, make_frame(idx, [1.1] * 10, [1.2] * 10, [1.0] * 10, [1.1] * 10), "utc+0")
    with pytest.raises(ValueError, match="M15 or shorter"):
        load_mt5_csv(p, server_tz="utc+0")


def test_mt5_clock_cannot_be_guessed_from_too_little_data(tmp_path):
    idx = pd.date_range("2026-01-13 22:00", periods=40, freq="15min", tz="UTC")
    p = tmp_path / "short.csv"
    write_mt5(p, make_frame(idx, [1.1] * 40, [1.2] * 40, [1.0] * 40, [1.1] * 40), "utc+0")
    with pytest.raises(ValueError, match="server_tz"):
        load_mt5_csv(p)


def test_load_csv_routes_mt5_files(tmp_path, weeks):
    from cisdbot.data import load_csv
    p = tmp_path / "x.csv"
    write_mt5(p, weeks, "ny+7")
    df = load_csv(p)
    assert (df.index == weeks.index).all() and "spread" in df
    assert df.attrs["mt5"]["server_tz"] == "ny+7"


@pytest.mark.parametrize("encoding", ["utf-16", "utf-8-sig"])
def test_mt5_export_in_utf16_or_bom_utf8_is_read(tmp_path, weeks, encoding):
    p = tmp_path / "x.csv"
    write_mt5(p, weeks.iloc[:300], "ny+7")
    q = tmp_path / "enc.csv"
    q.write_text(p.read_text(), encoding=encoding)
    df, info = load_mt5_csv(q, server_tz="ny+7")
    assert (df.index == weeks.index[:300]).all() and info["point"] == pytest.approx(1e-5)


def test_zipped_mt5_export_is_read(tmp_path, weeks):
    import zipfile
    p = tmp_path / "EURUSD_M15.csv"
    write_mt5(p, weeks, "ny+7")
    z = tmp_path / "EURUSD_M15.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as f:
        f.write(p, p.name)
    from cisdbot.data import load_csv
    df = load_csv(z)
    assert (df.index == weeks.index).all() and df.attrs["mt5"]["server_tz"] == "ny+7"
