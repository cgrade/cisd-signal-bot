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


def send_telegram(token: str, chat_id: str, text: str, timeout: float = 20) -> None:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text}).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=timeout) as resp:
        body = json.loads(resp.read().decode())
    if not body.get("ok"):
        raise RuntimeError(f"Telegram error: {body}")
