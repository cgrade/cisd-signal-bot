"""CRT model: C1 range, C2 sweeps it, CISD on the lower timeframe, take-profit at exactly 3R inside C1."""
import pandas as pd
import pytest

from cisdbot.config import PROFILES, Settings
from cisdbot.data import make_frame, synthetic_m15
from cisdbot.engine import generate_signals, rr_after_spread

PIP, SPREAD = 0.0001, 1.0
# No key level needed and no sub-structure trigger, so a hand-made sweep is enough.
PLAIN = Settings(crt_require_key_level=False, use_substructure_break=False)


def m15(rows, start="2026-01-06 02:00"):
    # 02:00 UTC in January = 21:00 New York = start of a 4-hour candle (they start at 17:00 NY).
    idx = pd.date_range(start, periods=len(rows), freq="15min", tz="UTC")
    o, h, l, c = zip(*rows)
    return make_frame(idx, o, h, l, c)


def c1(low=1.1000):
    """16 bars ranging between `low` and 1.1100."""
    rows = [(1.1050, 1.1100, 1.1040, 1.1060)]
    rows += [(1.1060, 1.1070, 1.1050, 1.1055)] * 13
    rows += [(1.1055, 1.1056, low, 1.1050), (1.1050, 1.1062, 1.1045, 1.1060)]
    return rows


SWEEP_THEN_CISD = [
    (1.1060, 1.1070, 1.1055, 1.1065),
    (1.1065, 1.1090, 1.1063, 1.1088),
    (1.1088, 1.1108, 1.1086, 1.1104),   # digs above C1 high (1.1100): the liquidity-seeking candle
    (1.1104, 1.1106, 1.1080, 1.1082),   # closes below its low -> CISD sell
] + [(1.1082, 1.1085, 1.1075, 1.1080)] * 14


def run(rows, settings=PLAIN):
    return generate_signals(m15(rows), PROFILES["H4"], settings, PIP, SPREAD)


def test_sweep_of_c1_high_then_cisd_gives_market_sell_at_exactly_3r():
    res = run(c1(low=1.0950) + SWEEP_THEN_CISD)
    assert len(res.signals) == 1, res.rejected
    sg = res.signals[0]
    assert sg.model == "crt" and sg.direction == -1 and sg.entry_type == "market"
    assert sg.entry == pytest.approx(1.1082)
    assert sg.sl == pytest.approx(1.1109)          # sweep high 1.1108 + 1 pip
    assert sg.crt_high == pytest.approx(1.1100) and sg.crt_low == pytest.approx(1.0950)
    assert rr_after_spread(-1, sg.entry, sg.sl, sg.tp, SPREAD * PIP) == pytest.approx(3.0)
    assert sg.tp >= sg.crt_low                     # 3R fits inside the range


def test_when_3r_does_not_fit_in_the_range_a_refined_limit_is_used():
    res = run(c1(low=1.1000) + SWEEP_THEN_CISD)
    assert len(res.signals) == 1, res.rejected
    sg = res.signals[0]
    assert sg.entry_type == "limit"
    assert sg.entry == pytest.approx(1.1088)       # open of the liquidity-seeking candle
    assert sg.tp >= 1.1000
    assert rr_after_spread(-1, sg.entry, sg.sl, sg.tp, SPREAD * PIP) == pytest.approx(3.0)


def test_no_3r_room_means_no_trade():
    res = run(c1(low=1.1000) + SWEEP_THEN_CISD, PLAIN.with_(allow_refined_entry=False))
    assert res.signals == []
    assert [r.reason for r in res.rejected] == ["no_room_for_3r"]


def test_c2_closing_above_c1_high_before_the_cisd_cancels_the_setup():
    c2 = [(1.1060, 1.1070, 1.1055, 1.1065)] * 10
    px = 1.1090
    for _ in range(6):                             # keeps making higher up-close candles above 1.1100
        c2.append((px, px + 0.0006, px - 0.0001, px + 0.0005))
        px += 0.0005
    c3 = [(px, px + 0.0001, 1.1040, 1.1045)] + [(1.1045, 1.1050, 1.1040, 1.1045)] * 15
    res = run(c1(low=1.0950) + c2 + c3)
    assert res.signals == []
    assert "crt_closed_outside" in [r.reason for r in res.rejected]


def test_forming_setup_is_reported_while_waiting_for_cisd():
    res = run(c1(low=1.0950) + SWEEP_THEN_CISD[:3])
    assert res.signals == []
    w = res.open_watch
    assert w is not None and w["direction"] == -1 and w["level_kind"] == "crt"
    assert w["confirm_close_beyond"] == pytest.approx(1.1086)
    assert w["crt_target"] == pytest.approx(1.0950)


@pytest.fixture(scope="module")
def base():
    return synthetic_m15(days=240, seed=11)


def test_crt_with_key_levels_on_synthetic_data_is_consistent_and_has_no_look_ahead(base):
    s = Settings(fvg_types=("perfect", "breakaway"))
    full = generate_signals(base, PROFILES["H4"], s, PIP, SPREAD).signals
    assert len(full) >= 2
    for sg in full:
        assert sg.model == "crt"
        assert rr_after_spread(sg.direction, sg.entry, sg.sl, sg.tp, SPREAD * PIP) == pytest.approx(3.0)
        assert (sg.room - sg.tp) * sg.direction >= -1e-12
        assert sg.sweep >= sg.crt_high if sg.direction == -1 else sg.sweep <= sg.crt_low
    cut = base.index[len(base) * 2 // 3]
    part = generate_signals(base[base.index < cut], PROFILES["H4"], s, PIP, SPREAD).signals
    assert [x.as_dict() for x in part if x.time <= cut] == [x.as_dict() for x in full if x.time <= cut]


def test_structure_too_mode_only_keeps_signals_with_structure(base):
    s = Settings(fvg_types=("perfect", "breakaway"))
    both = generate_signals(base, PROFILES["H4"], s.with_(bias_mode="structure_too"), PIP, SPREAD)
    assert "against_structure" in {r.reason for r in both.rejected}
    plain = generate_signals(base, PROFILES["H4"], s, PIP, SPREAD)
    assert "against_structure" not in {r.reason for r in plain.rejected}


# ---- Key level vs POI (Techriz): premium/discount for key levels, every entry names its POI ----

def test_market_signal_names_the_cisd_block_as_its_poi():
    sg = run(c1(low=1.0950) + SWEEP_THEN_CISD).signals[0]
    assert sg.poi_kind == "cisd_ob"
    assert sg.poi_top == pytest.approx(1.1108)      # sweep extreme
    assert sg.poi_bottom == pytest.approx(1.1088)   # open of the liquidity-seeking candle


def test_limit_entry_sits_on_the_poi_edge():
    sg = run(c1(low=1.1000) + SWEEP_THEN_CISD).signals[0]
    assert sg.entry_type == "limit" and sg.poi_kind in {"cisd_ob", "ltf_fvg"}
    assert sg.entry == pytest.approx(sg.poi_bottom)  # sells: the POI's lower (proximal) edge


def _fake_range(direction_ok: bool):
    def f(df, swings, direction, upto, known_by=None):
        if direction_ok:
            return (-200.0, -100.0) if direction == -1 else (100.0, 200.0)
        return (100.0, 200.0) if direction == -1 else (-200.0, -100.0)
    return f


def test_key_level_on_wrong_side_of_equilibrium_is_rejected(base, monkeypatch):
    import cisdbot.engine as eng
    monkeypatch.setattr(eng, "dealing_range", _fake_range(direction_ok=False))
    res = generate_signals(base, PROFILES["H4"], Settings(fvg_types=("perfect", "breakaway")), PIP, SPREAD)
    assert res.signals == []
    assert {"not_in_premium", "not_in_discount"} <= {r.reason for r in res.rejected}


def test_equilibrium_is_recorded_and_no_range_allows_the_level(base, monkeypatch):
    import cisdbot.engine as eng
    s = Settings(fvg_types=("perfect", "breakaway"))
    monkeypatch.setattr(eng, "dealing_range", _fake_range(direction_ok=True))
    ok = generate_signals(base, PROFILES["H4"], s, PIP, SPREAD).signals
    assert ok and all(sg.eq == pytest.approx(-150.0 if sg.direction == -1 else 150.0) for sg in ok)
    monkeypatch.setattr(eng, "dealing_range", lambda *a, **k: None)
    none = generate_signals(base, PROFILES["H4"], s, PIP, SPREAD).signals
    off = generate_signals(base, PROFILES["H4"], s.with_(crt_premium_discount=False), PIP, SPREAD).signals
    assert [x.time for x in none] == [x.time for x in off] and all(x.eq is None for x in none)
