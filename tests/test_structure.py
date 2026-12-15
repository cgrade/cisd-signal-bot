import pandas as pd

from cisdbot.structure import find_swings, structure_bias, dealing_range
from tests.helpers import bars


def test_three_candle_swing_high_and_low_known_one_candle_later():
    df = bars([(1, 2, 0.5, 1.5), (1.5, 3, 1, 2), (2, 2.5, 0.2, 0.4), (0.4, 1, 0.3, 0.8)])
    swings = find_swings(df)
    highs = [s for s in swings if s.kind == "high"]
    lows = [s for s in swings if s.kind == "low"]
    assert [(s.i, s.price) for s in highs] == [(1, 3)]
    assert [(s.i, s.price) for s in lows] == [(2, 0.2)]
    assert highs[0].known_at == df["close_time"].iloc[2]


def test_equal_highs_are_not_a_swing():
    df = bars([(1, 2, 0.5, 1.5), (1.5, 3, 1, 2), (2, 3, 1, 1.2), (1.2, 1.5, 0.9, 1)])
    assert [s for s in find_swings(df) if s.kind == "high"] == []


def test_intermediate_term_high_has_lower_swing_highs_both_sides():
    # highs: swing 2, swing 5 (ITH), swing 3
    seq = [(1, 1.5, 1, 1.2), (1.2, 2, 1.1, 1.5), (1.5, 1.6, 0.9, 1.0), (1, 5, 1, 4),
           (2.7, 2.8, 2, 2.2), (2.2, 3, 2.1, 2.5), (2.5, 2.6, 1.5, 1.6), (1.6, 1.7, 1.4, 1.5)]
    highs = [s for s in find_swings(bars(seq)) if s.kind == "high"]
    terms = {s.price: s.term for s in highs}
    assert terms == {2: "short", 5: "intermediate", 3: "short"}


def test_body_close_above_swing_high_turns_bias_bullish_but_wick_does_not():
    seq = [(1, 1.5, 1, 1.2), (1.2, 2, 1.1, 1.5), (1.5, 1.6, 0.9, 1.0),
           (1.0, 2.5, 0.95, 1.8),   # wick above 2, close below: no break
           (1.8, 2.6, 1.7, 2.4)]    # close above 2: bullish break
    df = bars(seq)
    bias, breaks = structure_bias(df, find_swings(df))
    assert list(bias) == [0, 0, 0, 0, 1]
    assert breaks[0].i == 4 and breaks[0].direction == 1 and breaks[0].level == 2


def test_body_close_below_swing_low_turns_bias_bearish():
    seq = [(2, 2.1, 1.8, 1.9), (1.9, 2.0, 1.0, 1.5), (1.5, 1.9, 1.4, 1.8),
           (1.8, 1.85, 0.9, 1.2),   # wick below 1.0 only
           (1.2, 1.3, 0.7, 0.8)]    # close below 1.0
    df = bars(seq)
    bias, breaks = structure_bias(df, find_swings(df))
    assert list(bias) == [0, 0, 0, 0, -1]
    assert breaks[0].direction == -1


def test_dealing_range_bullish_uses_last_swing_low_to_highest_high():
    seq = [(1, 1.5, 1, 1.2), (1.2, 1.3, 0.5, 0.8), (0.8, 2, 0.7, 1.9), (1.9, 3, 1.8, 2.9),
           (2.9, 2.95, 2.0, 2.2)]
    df = bars(seq)
    swings = find_swings(df)
    lo, hi = dealing_range(df, swings, direction=1, upto=len(df) - 1)
    assert (lo, hi) == (0.5, 3)
