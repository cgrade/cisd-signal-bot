from cisdbot.levels import find_fvgs, find_order_blocks, swing_levels
from cisdbot.structure import find_swings, structure_bias
from tests.helpers import bars

C1 = (1.00, 1.10, 0.95, 1.05)


def fvg_of(c3):
    df = bars([C1, (1.05, 1.60, 1.04, 1.55), c3])  # C2 closes above C1 high (1.10)
    return find_fvgs(df)


def test_perfect_fvg_consolidation_third_candle():
    (g,) = fvg_of((1.55, 1.58, 1.30, 1.40))  # gap 1.10..1.30 = 40% of potential 0.50
    assert (g.direction, g.bottom, g.top, g.meta["fvg_type"]) == (1, 1.10, 1.30, "perfect")
    assert g.known_at == g.meta["c3_close_time"]


def test_rejection_fvg_when_third_candle_takes_back_most_of_it():
    (g,) = fvg_of((1.55, 1.56, 1.15, 1.18))  # gap 0.05 = 10% of potential
    assert g.meta["fvg_type"] == "rejection"


def test_breakaway_fvg_when_third_candle_closes_above_second_high():
    (g,) = fvg_of((1.55, 1.80, 1.50, 1.75))
    assert g.meta["fvg_type"] == "breakaway"


def test_no_fvg_if_second_candle_does_not_close_above_first_high():
    df = bars([C1, (1.05, 1.60, 1.04, 1.08), (1.08, 1.30, 1.20, 1.25)])
    assert find_fvgs(df) == []


def test_bearish_fvg_mirror():
    df = bars([(2.0, 2.05, 1.90, 1.95), (1.95, 1.96, 1.40, 1.45), (1.45, 1.70, 1.42, 1.60)])
    (g,) = find_fvgs(df)
    assert (g.direction, g.bottom, g.top, g.meta["fvg_type"]) == (-1, 1.70, 1.90, "perfect")


def test_bullish_order_block_is_last_down_close_candle_before_bos():
    seq = [(1, 1.5, 1, 1.2), (1.2, 2, 1.1, 1.5), (1.5, 1.6, 0.9, 1.0),   # swing high 2 at i=1
           (1.0, 1.05, 0.8, 0.85),   # down-close: the order block
           (0.85, 2.3, 0.84, 2.2)]   # body close above 2: BOS
    df = bars(seq)
    _, breaks = structure_bias(df, find_swings(df))
    (ob,) = find_order_blocks(df, breaks)
    assert (ob.kind, ob.direction, ob.bottom, ob.top) == ("ob", 1, 0.8, 1.05)
    assert ob.known_at == df["close_time"].iloc[4]


def test_swing_levels_lows_are_buy_levels_highs_are_sell_levels():
    df = bars([(1, 2, 0.5, 1.5), (1.5, 3, 1, 2), (2, 2.5, 0.2, 0.4), (0.4, 1, 0.3, 0.8)])
    lv = swing_levels(find_swings(df))
    assert {(x.direction, x.bottom, x.top) for x in lv} == {(-1, 3, 3), (1, 0.2, 0.2)}


# ---- Morning Star order block (Techriz: source, liquidity clear, engulf) ----
from cisdbot.levels import find_morning_star_obs  # noqa: E402


def test_morning_star_bullish():
    df = bars([(1.10, 1.101, 1.088, 1.090),   # source: down close
               (1.090, 1.093, 1.085, 1.092),  # clears the source low, closes back inside
               (1.092, 1.106, 1.091, 1.105)])  # engulf: closes above the source open
    (ob,) = find_morning_star_obs(df)
    assert (ob.kind, ob.direction, ob.bottom, ob.top) == ("ms_ob", 1, 1.085, 1.10)
    assert ob.known_at == df["close_time"].iloc[2]
    assert ob.meta["entry_ref"] == 1.10


def test_morning_star_needs_sweep_of_source_low():
    df = bars([(1.10, 1.101, 1.088, 1.090),
               (1.090, 1.093, 1.089, 1.092),   # does not trade below 1.088
               (1.092, 1.106, 1.091, 1.105)])
    assert find_morning_star_obs(df) == []


def test_morning_star_bearish_mirror():
    df = bars([(1.10, 1.112, 1.099, 1.110),   # source: up close
               (1.110, 1.115, 1.107, 1.108),  # takes the source high
               (1.108, 1.109, 1.094, 1.095)])  # closes below the source open
    (ob,) = find_morning_star_obs(df)
    assert (ob.direction, ob.bottom, ob.top) == (-1, 1.10, 1.115)
