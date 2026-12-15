import pandas as pd

from cisdbot.data import make_frame


def bars(rows, start="2026-01-05 00:00", freq="1h"):
    """rows = [(open, high, low, close), ...] -> frame with close_time."""
    idx = pd.date_range(start, periods=len(rows), freq=freq, tz="UTC")
    o, h, l, c = zip(*rows) if rows else ([], [], [], [])
    df = make_frame(idx, o, h, l, c)
    df["close_time"] = df.index + pd.Timedelta(freq)
    return df
