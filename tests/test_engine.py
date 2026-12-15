import pandas as pd
import pytest

from cisdbot.config import PROFILES, Settings
from cisdbot.data import synthetic_m15
from cisdbot.engine import generate_signals

PIP, SPREAD = 0.0001, 1.0
# Looser than defaults so synthetic data produces enough signals to test the plumbing.
LOOSE = Settings(fvg_types=("perfect", "breakaway"), require_bias_agreement=False)


@pytest.fixture(scope="module")
def base():
    return synthetic_m15(days=240, seed=11)


def run(df, settings=LOOSE, profile="H4"):
    return generate_signals(df, PROFILES[profile], settings, PIP, SPREAD)


def test_engine_produces_signals_that_respect_min_rr_and_sides(base):
    res = run(base)
    assert len(res.signals) >= 3, [r.reason for r in res.rejected][:20]
    for sg in res.signals:
        assert sg.rr >= 3.0
        if sg.direction == 1:
            assert sg.sl < sg.entry < sg.tp
        else:
            assert sg.tp < sg.entry < sg.sl
        if sg.entry_type == "limit":
            assert sg.expiry > sg.time


def test_no_look_ahead_truncated_data_gives_same_earlier_signals(base):
    cut = base.index[len(base) * 2 // 3]
    full = run(base).signals
    part = run(base[base.index < cut]).signals
    full_before = [s.as_dict() for s in full if s.time <= cut]
    part_before = [s.as_dict() for s in part if s.time <= cut]
    assert part_before == full_before
    assert len(full_before) >= 1


def test_rejections_carry_reasons(base):
    res = run(base, Settings())
    reasons = {r.reason for r in res.rejected}
    assert reasons <= {"busy_watching", "against_bias", "bias_tf_disagrees", "no_dealing_range",
                       "not_in_discount", "not_in_premium", "expired", "level_broken",
                       "outside_session", "no_target", "rr_below_min"}
    assert reasons


def test_session_filter_only_keeps_signals_inside_windows(base):
    res = run(base, LOOSE.with_(sessions=((7, 16),)))
    assert all(7 <= s.time.hour < 16 for s in res.signals)


def test_d1_profile_runs(base):
    run(base, LOOSE, "D1")
