import json
from datetime import timedelta

from cisdbot.config import Settings
from cisdbot.data import synthetic_m15
from cisdbot.live import complete_bars, new_signal_ids, write_snapshot


def test_snapshot_files_and_fields(tmp_path):
    base = synthetic_m15(days=200, seed=5)
    now = base.index[-1].to_pydatetime() + timedelta(minutes=15)
    state = write_snapshot(tmp_path, {"EURUSD": base}, ["H4", "D1"], Settings(), now)
    on_disk = json.loads((tmp_path / "state.json").read_text())
    assert on_disk == json.loads(json.dumps(state))
    st = state["symbols"][0]
    assert st["symbol"] == "EURUSD" and st["price"] is not None
    assert {c["profile"] for c in st["crt"]} == {"H4", "D1"}
    for sg in st["signals"]:
        assert sg["rr"] == 3.0 and sg["status"] in {"won", "lost", "open", "waiting_fill", "expired",
                                                    "cancelled", "skipped"}
    for tf in ("15min", "1h", "4h", "1D", "1W"):
        rows = json.loads((tmp_path / "candles" / f"EURUSD_{tf}.json").read_text())
        assert rows and len(rows[0]) == 5
    # alerts: everything in the window is new once, then never again
    fresh = new_signal_ids(state, set(), 10 ** 7, now)
    assert len(fresh) == len(st["signals"])
    assert new_signal_ids(state, {s["id"] for s in fresh}, 10 ** 7, now) == []


def test_forming_m15_bar_is_dropped():
    base = synthetic_m15(days=5, seed=1)
    now = base.index[-1].to_pydatetime() + timedelta(minutes=7)
    assert len(complete_bars(base, now)) == len(base) - 1


def test_signal_and_forming_rows_carry_poi_and_checklist(tmp_path):
    base = synthetic_m15(days=300, seed=7)
    now = base.index[-1].to_pydatetime() + timedelta(minutes=15)
    state = write_snapshot(tmp_path, {"EURUSD": base}, ["H4", "D1"], Settings(), now)
    st = state["symbols"][0]
    assert st["signals"], "synthetic data should give at least one recent signal"
    for sg in st["signals"]:
        assert sg["poi_kind"] in {"cisd_ob", "ltf_fvg"}
        assert sg["poi_bottom"] <= sg["poi_top"]
        assert sg["key_tf"] in {"4h", "1D"} and sg["entry_tf"] in {"15min", "1h"}
        labels = [c["label"] for c in sg["checks"]]
        assert len(labels) == 5 and all(c["ok"] in (True, None) for c in sg["checks"])
        assert sg["checks"][3]["ok"] is True and sg["checks"][4]["ok"] is True
    for f in st["forming"]:
        assert len(f["checks"]) == 5 and f["checks"][3]["ok"] is None and f["checks"][4]["ok"] is None
    assert state["settings"]["crt_premium_discount"] is True


def test_checks_wording():
    from cisdbot.live import _checks
    c = _checks("SELL", "fvg", "1D", "1h", eq=None, level_mid=1.1, confirmed=False, confirm_beyond=1.0950)
    assert c[0] == {"label": "CRT: Daily candle swept the previous candle's high", "ok": True}
    assert c[1] == {"label": "Price reached a Daily FVG key level", "ok": True}
    assert c[2]["ok"] is None and "no range yet" in c[2]["label"]
    assert c[3] == {"label": "Waiting for a 1H close below 1.095 (CISD)", "ok": None}
    c = _checks("BUY", "ms_ob", "4h", "15min", eq=1.2, level_mid=1.1, confirmed=True)
    assert c[1]["label"] == "Price reached a 4H Morning Star OB key level"
    assert c[2] == {"label": "Key level is in discount (below the 50% line at 1.2)", "ok": True}
    assert c[3] == {"label": "CISD confirmed on 15m", "ok": True}
    assert c[4] == {"label": "3R take-profit fits inside the CRT range", "ok": True}
