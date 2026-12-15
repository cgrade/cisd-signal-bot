"""Command line: synth | download | backtest | signals.  Run ``python -m cisdbot <command> -h``."""
from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import fields
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from .config import INSTRUMENTS, PROFILES, Settings
from .data import fetch_dukascopy, load_csv, save_csv, synthetic_m15


def _settings(pairs: list[str] | None) -> Settings:
    s = Settings()
    if not pairs:
        return s
    types = {f.name: type(getattr(s, f.name)) for f in fields(s)}
    kw = {}
    for pair in pairs:
        key, _, raw = pair.partition("=")
        if key not in types:
            sys.exit(f"unknown setting {key!r}; options: {', '.join(types)}")
        if key == "fvg_types":
            kw[key] = tuple(x for x in raw.split(",") if x)
        elif key == "sessions":
            kw[key] = tuple(tuple(int(v) for v in w.split("-")) for w in raw.split(",")) if raw else None
        elif types[key] is bool:
            kw[key] = raw.lower() in ("1", "true", "yes", "on")
        else:
            kw[key] = types[key](raw)
    return s.with_(**kw)


def _instrument(symbol: str):
    try:
        return INSTRUMENTS[symbol.upper()]
    except KeyError:
        sys.exit(f"unknown symbol {symbol}; add it to cisdbot/config.py INSTRUMENTS")


def cmd_synth(a) -> None:
    df = synthetic_m15(days=a.days, seed=a.seed)
    save_csv(df, a.out)
    print(f"wrote {len(df)} SYNTHETIC M15 bars to {a.out} (random walk, not market data)")


def cmd_download(a) -> None:
    inst = _instrument(a.symbol)
    start = datetime.fromisoformat(a.start).replace(tzinfo=timezone.utc)
    end = datetime.fromisoformat(a.end).replace(tzinfo=timezone.utc) if a.end else datetime.now(timezone.utc)
    df = fetch_dukascopy(inst.dukascopy_code, start, end)
    save_csv(df, a.out)
    print(f"wrote {len(df)} M15 bars {df.index.min()} .. {df.index.max()} to {a.out}")


def cmd_backtest(a) -> None:
    from .backtest import simulate, summarize
    from .engine import generate_signals

    inst = _instrument(a.symbol)
    s = _settings(a.set)
    spread_pips = a.spread if a.spread is not None else inst.spread_pips
    base = load_csv(a.data)
    if a.start:
        base = base[base.index >= pd.Timestamp(a.start, tz="UTC")]
    if a.end:
        base = base[base.index < pd.Timestamp(a.end, tz="UTC")]
    signals, rejected = [], []
    for name in a.profiles:
        res = generate_signals(base, PROFILES[name], s, inst.pip, spread_pips)
        signals += res.signals
        rejected += res.rejected
    trades = simulate(signals, base, s, spread_pips * inst.pip)
    summary = summarize(trades, s)
    summary.update({"symbol": inst.symbol, "profiles": a.profiles, "spread_pips": spread_pips,
                    "data": str(a.data), "from": str(base.index.min()), "to": str(base.index.max()),
                    "settings": {f.name: getattr(s, f.name) for f in fields(s)}})
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    trades.to_csv(out / "trades.csv", index=False)
    pd.DataFrame([r.__dict__ for r in rejected]).to_csv(out / "rejected.csv", index=False)
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str))
    _plot_equity(trades, s, out / "equity.png")
    if a.charts and len(trades):
        from .charts import chart_trades
        chart_trades(trades, base, s, out / "charts", inst.symbol, inst.pip, a.charts)
    print(json.dumps({k: v for k, v in summary.items() if k != "settings"}, indent=2, default=str))
    print(f"\nfiles in {out}/: trades.csv rejected.csv summary.json equity.png"
          + (" charts/" if a.charts else ""))


def _plot_equity(trades: pd.DataFrame, s: Settings, path: Path) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return
    done = trades[trades["outcome"].isin(["tp", "sl", "open_at_end"])] if len(trades) else trades
    eq = [s.starting_equity]
    for r in done.get("r", []):
        eq.append(eq[-1] * (1 + s.risk_per_trade * r))
    fig, ax = plt.subplots(figsize=(9, 4))
    ax.plot(range(len(eq)), eq, color="#2a6f97", linewidth=1.6)
    ax.set_xlabel("trade #")
    ax.set_ylabel("equity")
    ax.set_title(f"Equity curve ({s.risk_per_trade:.0%} risk per trade)")
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)


def cmd_signals(a) -> None:
    from .engine import generate_signals
    from .notify import format_signal, send_telegram

    s = _settings(a.set)
    now = datetime.now(timezone.utc)
    state_path = Path(a.state) if a.state else None
    sent = set(json.loads(state_path.read_text())) if state_path and state_path.exists() else set()
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    found = 0
    for sym in a.symbols:
        inst = _instrument(sym)
        if a.data:
            base = load_csv(a.data)
            now = base.index[-1].to_pydatetime() + timedelta(minutes=15)
        else:
            base = fetch_dukascopy(inst.dukascopy_code, now - timedelta(days=a.lookback_days), now)
        for name in a.profiles:
            res = generate_signals(base, PROFILES[name], s, inst.pip, inst.spread_pips)
            fresh = [g for g in res.signals if g.time >= pd.Timestamp(now) - pd.Timedelta(minutes=a.window_minutes)]
            for g in fresh:
                key = f"{inst.symbol}|{g.profile}|{g.time.isoformat()}|{g.direction}"
                if key in sent:
                    continue
                text = format_signal(inst.symbol, g, inst.pip)
                print(text, "\n")
                if token and chat and not a.dry_run:
                    send_telegram(token, chat, text)
                sent.add(key)
                found += 1
            if res.open_watch:
                print(f"[{inst.symbol} {name}] watching for CISD: {res.open_watch}")
    if state_path:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(sorted(sent)[-500:]))
    print(f"{found} new signal(s) at {now:%Y-%m-%d %H:%M} UTC"
          + ("" if token and chat else " (Telegram not configured: printed only)"))


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="cisdbot", description="CISD confirmation signal bot")
    sub = p.add_subparsers(dest="cmd", required=True)

    q = sub.add_parser("synth", help="write synthetic M15 data for pipeline testing")
    q.add_argument("--days", type=int, default=730)
    q.add_argument("--seed", type=int, default=7)
    q.add_argument("--out", default="data/SYNTH_M15.csv")
    q.set_defaults(fn=cmd_synth)

    q = sub.add_parser("download", help="download M15 bid bars from Dukascopy (free)")
    q.add_argument("--symbol", default="EURUSD")
    q.add_argument("--start", required=True, help="YYYY-MM-DD")
    q.add_argument("--end", help="YYYY-MM-DD (default: now)")
    q.add_argument("--out", required=True)
    q.set_defaults(fn=cmd_download)

    q = sub.add_parser("backtest", help="backtest on an M15 CSV")
    q.add_argument("--data", required=True)
    q.add_argument("--symbol", default="EURUSD")
    q.add_argument("--profiles", nargs="+", default=["H4"], choices=list(PROFILES))
    q.add_argument("--spread", type=float, help="spread in pips (default: per instrument)")
    q.add_argument("--start")
    q.add_argument("--end")
    q.add_argument("--set", nargs="*", help="override settings, e.g. min_rr=2.5 fvg_types=perfect,breakaway")
    q.add_argument("--out", default="results/latest")
    q.add_argument("--charts", type=int, default=0, help="draw this many sample trades (half wins, half losses)")
    q.set_defaults(fn=cmd_backtest)

    q = sub.add_parser("signals", help="check for fresh signals and send them to Telegram")
    q.add_argument("--symbols", nargs="+", default=["EURUSD"])
    q.add_argument("--profiles", nargs="+", default=["H4"], choices=list(PROFILES))
    q.add_argument("--lookback-days", type=int, default=400)
    q.add_argument("--window-minutes", type=int, default=360,
                   help="report signals confirmed within this many minutes (deduplicated via --state)")
    q.add_argument("--state", default="state/sent.json")
    q.add_argument("--data", help="use a CSV instead of downloading (testing)")
    q.add_argument("--dry-run", action="store_true")
    q.add_argument("--set", nargs="*")
    q.set_defaults(fn=cmd_signals)

    a = p.parse_args(argv)
    a.fn(a)
