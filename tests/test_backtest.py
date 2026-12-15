import pandas as pd
import pytest

from cisdbot.backtest import simulate, summarize
from cisdbot.config import Settings
from cisdbot.engine import Signal
from tests.helpers import bars

T0 = pd.Timestamp("2026-01-05 00:00", tz="UTC")
SP = 0.0001


def sig(direction=1, entry_type="market", entry=1.10, sl=1.09, tp=1.13, t=T0, expiry=None):
    return Signal("H4", direction, t, entry_type, entry, sl, tp, 3.0, "fvg", "perfect",
                  1.0, 1.1, t, "lsc", expiry)


def m15(rows):
    return bars(rows, start="2026-01-05 00:00", freq="15min")


def test_market_buy_fills_next_open_plus_spread_and_hits_target():
    df = m15([(1.100, 1.105, 1.098, 1.104), (1.104, 1.131, 1.103, 1.130)])
    tr = simulate([sig()], df, Settings(), SP)
    row = tr.iloc[0]
    assert row.outcome == "tp" and row.fill == pytest.approx(1.1001)
    assert row.r == pytest.approx((1.13 - 1.1001) / (1.1001 - 1.09))


def test_stop_and_target_in_same_candle_counts_as_loss():
    df = m15([(1.100, 1.140, 1.080, 1.100)])
    row = simulate([sig()], df, Settings(), SP).iloc[0]
    assert row.outcome == "sl" and row.r == pytest.approx(-1.0)


def test_limit_buy_fills_when_bid_touches_entry_then_stops_out():
    s = sig(entry_type="limit", entry=1.095, sl=1.09, tp=1.13, expiry=T0 + pd.Timedelta("2h"))
    df = m15([(1.100, 1.102, 1.096, 1.100), (1.100, 1.101, 1.094, 1.097), (1.097, 1.098, 1.085, 1.086)])
    row = simulate([s], df, Settings(), SP).iloc[0]
    assert row.outcome == "sl" and row.fill == pytest.approx(1.0951)


def test_limit_cancelled_if_target_reached_first_or_expired():
    s = sig(entry_type="limit", entry=1.095, sl=1.09, tp=1.13, expiry=T0 + pd.Timedelta("30min"))
    df = m15([(1.10, 1.131, 1.099, 1.12), (1.12, 1.12, 1.09, 1.10)])
    assert simulate([s], df, Settings(), SP).iloc[0].outcome == "cancelled_target_first"
    df2 = m15([(1.10, 1.11, 1.099, 1.10), (1.10, 1.11, 1.099, 1.10), (1.10, 1.10, 1.08, 1.09)])
    assert simulate([s], df2, Settings(), SP).iloc[0].outcome == "expired"


def test_sell_pays_spread_on_exit():
    s = sig(direction=-1, entry=1.10, sl=1.11, tp=1.07)
    df = m15([(1.100, 1.101, 1.090, 1.095), (1.095, 1.096, 1.0699, 1.07)])
    row = simulate([s], df, Settings(), SP).iloc[0]
    # target 1.07 is an ask price; bid must reach 1.0699
    assert row.outcome == "tp" and row.r == pytest.approx((1.10 - 1.07) / (1.11 - 1.10))


def test_second_signal_skipped_while_position_open():
    df = m15([(1.100, 1.105, 1.098, 1.104)] * 4 + [(1.104, 1.131, 1.103, 1.130)])
    a, b = sig(), sig(t=T0 + pd.Timedelta("15min"))
    tr = simulate([a, b], df, Settings(), SP)
    assert list(tr.outcome) == ["tp", "skipped_busy"]


def test_summary_numbers():
    df = m15([(1.100, 1.105, 1.098, 1.104), (1.104, 1.131, 1.103, 1.130),
              (1.130, 1.131, 1.080, 1.085)])
    tr = simulate([sig(), sig(t=T0 + pd.Timedelta("30min"), entry=1.13, sl=1.12, tp=1.20)],
                  df, Settings(), SP)
    sm = summarize(tr, Settings())
    assert sm["trades"] == 2 and sm["wins"] == 1 and sm["win_rate"] == 0.5
    assert sm["final_equity"] < 10_000 * 1.01 ** 3.0 and sm["max_drawdown_pct"] > 0


def test_per_bar_spread_column_is_used_when_no_flat_spread_given():
    df = m15([(1.10, 1.105, 1.095, 1.10), (1.100, 1.101, 1.099, 1.100), (1.10, 1.131, 1.099, 1.13)])
    df["spread"] = [0.0001, 0.0005, 0.0001]          # wide spread on the fill bar (e.g. rollover)
    t = simulate([sig(t=T0 + pd.Timedelta("15min"))], df, Settings(), spread=None).iloc[0]
    assert t["fill"] == pytest.approx(1.1005)         # entry pays the fill bar's 5-pip spread
    assert t["outcome"] == "tp"


def test_sell_exit_uses_that_bars_spread():
    df = m15([(1.10, 1.101, 1.099, 1.10), (1.10, 1.1015, 1.099, 1.10)])
    df["spread"] = [0.0001, 0.0006]
    t = simulate([sig(-1, sl=1.102, tp=1.07)], df, Settings(), spread=None).iloc[0]
    assert t["outcome"] == "sl"                        # bid high 1.1015 + 6 pips = ask 1.1021 >= stop


def test_flat_spread_argument_overrides_column():
    df = m15([(1.10, 1.101, 1.099, 1.10), (1.10, 1.1015, 1.099, 1.10)])
    df["spread"] = [0.0001, 0.0006]
    t = simulate([sig(-1, sl=1.102, tp=1.07)], df, Settings(), spread=0.0001).iloc[0]
    assert t["outcome"] == "open_at_end"
