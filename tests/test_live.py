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
