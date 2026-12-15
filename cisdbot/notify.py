"""Telegram notifications (free Bot API; create a bot with @BotFather)."""
from __future__ import annotations

import json
import urllib.parse
import urllib.request

from .engine import Signal


def format_signal(symbol: str, sig: Signal, pip: float) -> str:
    side = "BUY" if sig.direction == 1 else "SELL"
    digits = max(0, len(f"{pip:.10f}".rstrip("0").split(".")[1]) + 1)
    f = lambda x: f"{x:.{digits}f}"  # noqa: E731
    risk_pips = abs(sig.entry - sig.sl) / pip
    lines = [
        f"{side} {symbol} — CISD ({sig.profile} key level → {sig.trigger})",
        f"Entry: {sig.entry_type.upper()} {f(sig.entry)}",
        f"SL: {f(sig.sl)}  ({risk_pips:.1f} pips)",
        f"TP: {f(sig.tp)}  (RR {sig.rr:.2f})",
        f"Level: {sig.level_type} {f(sig.level_bottom)}–{f(sig.level_top)}",
        f"Confirmed: {sig.time:%Y-%m-%d %H:%M} UTC",
    ]
    if sig.expiry is not None:
        lines.append(f"Limit expires: {sig.expiry:%Y-%m-%d %H:%M} UTC")
    lines.append("Not financial advice. Verify on your chart before trading.")
    return "\n".join(lines)


def format_row(sg: dict, pip: float) -> str:
    """Same message for a live-snapshot signal row (see cisdbot.live)."""
    from datetime import datetime, timezone
    digits = max(0, len(f"{pip:.10f}".rstrip("0").split(".")[1]) + 1)
    f = lambda x: f"{x:.{digits}f}"  # noqa: E731
    t = lambda x: datetime.fromtimestamp(x, timezone.utc).strftime("%Y-%m-%d %H:%M")  # noqa: E731
    lines = [
        f"{sg['side']} {sg['symbol']} — {sg['profile']} CRT + CISD",
        f"Entry: {sg['entry_type'].upper()} {f(sg['entry'])}",
        f"SL: {f(sg['sl'])}  ({abs(sg['entry'] - sg['sl']) / pip:.1f} pips)",
        f"TP: {f(sg['tp'])}  ({sg['rr']:g}R)",
        f"Key level: {sg['level_kind']}  CRT range {f(sg['crt_low'])}–{f(sg['crt_high'])}"
        if sg.get("crt_high") is not None else f"Key level: {sg['level_kind']}",
        f"Confirmed: {t(sg['time'])} UTC",
    ]
    if sg.get("expiry"):
        lines.append(f"Limit expires: {t(sg['expiry'])} UTC")
    lines.append("Front test, not financial advice. Verify on your chart before trading.")
    return "\n".join(lines)


def send_telegram(token: str, chat_id: str, text: str, timeout: float = 20) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=timeout) as resp:
        body = json.loads(resp.read().decode())
    if not body.get("ok"):
        raise RuntimeError(f"Telegram error: {body}")
