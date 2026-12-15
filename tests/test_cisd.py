import numpy as np

from cisdbot.cisd import watch_cisd
from cisdbot.config import Settings


def arr(rows):
    return tuple(np.array(x, dtype=float) for x in zip(*rows))


S = Settings()
NO_SUB = (np.array([], dtype=int), np.array([], dtype=int), np.array([]))


def test_down_close_lsc_then_close_above_its_high_confirms_buy():
    rows = [(1.30, 1.31, 1.18, 1.20),   # 0 taps level [1.15, 1.25] with a down-close candle (LSC)
            (1.20, 1.22, 1.16, 1.21),   # 1 up candle, new low -> LSC stays the last down-close (0)
            (1.21, 1.33, 1.20, 1.32)]   # 2 closes above LSC high 1.31 -> confirmed
    r = watch_cisd(*arr(rows), start=0, direction=1, level_bottom=1.15, level_top=1.25,
                   sub=NO_SUB, settings=S)
    assert r.ok and r.confirm_idx == 2 and r.lsc_idx == 0
    assert r.extreme == 1.16 and r.extreme_idx == 1


def test_close_below_level_bottom_cancels():
    rows = [(1.30, 1.31, 1.18, 1.20), (1.20, 1.21, 1.10, 1.12)]
    r = watch_cisd(*arr(rows), start=0, direction=1, level_bottom=1.15, level_top=1.25,
                   sub=NO_SUB, settings=S)
    assert not r.ok and r.reason == "level_broken"


def test_expires_after_max_bars():
    rows = [(1.30, 1.31, 1.18, 1.20)] + [(1.20, 1.25, 1.19, 1.21)] * 5
    r = watch_cisd(*arr(rows), start=0, direction=1, level_bottom=1.15, level_top=1.25,
                   sub=NO_SUB, settings=S.with_(cisd_max_bars=3))
    assert not r.ok and r.reason == "expired"


def test_substructure_break_confirms_before_lsc_high():
    rows = [(1.40, 1.41, 1.18, 1.20),   # 0 long LSC, high 1.41
            (1.20, 1.27, 1.17, 1.25),   # 1 minor swing high 1.27
            (1.25, 1.26, 1.19, 1.22),   # 2 confirms swing at 1
            (1.22, 1.30, 1.21, 1.29)]   # 3 closes above 1.27 (sub-structure break), below 1.41
    sub = (np.array([1]), np.array([2]), np.array([1.27]))
    r = watch_cisd(*arr(rows), start=0, direction=1, level_bottom=1.15, level_top=1.25,
                   sub=sub, settings=S)
    assert r.ok and r.confirm_idx == 3 and r.trigger == "substructure"
    r2 = watch_cisd(*arr(rows), start=0, direction=1, level_bottom=1.15, level_top=1.25,
                    sub=sub, settings=S.with_(use_substructure_break=False))
    assert not r2.ok


def test_open_trigger_confirms_on_body_engulf():
    rows = [(1.30, 1.31, 1.18, 1.20), (1.20, 1.305, 1.19, 1.302)]
    r = watch_cisd(*arr(rows), start=0, direction=1, level_bottom=1.15, level_top=1.25,
                   sub=NO_SUB, settings=S.with_(cisd_trigger="open"))
    assert r.ok and r.confirm_idx == 1


def test_sell_mirror():
    rows = [(1.20, 1.32, 1.19, 1.30),   # up-close LSC into sell level [1.25, 1.35]
            (1.30, 1.34, 1.28, 1.29),   # new high 1.34, down candle -> LSC stays 0
            (1.29, 1.30, 1.17, 1.18)]   # close below LSC low 1.19
    r = watch_cisd(*arr(rows), start=0, direction=-1, level_bottom=1.25, level_top=1.35,
                   sub=NO_SUB, settings=S)
    assert r.ok and r.confirm_idx == 2 and r.extreme == 1.34
