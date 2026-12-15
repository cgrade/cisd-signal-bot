"""Settings, timeframe profiles and instrument specs.

Every rule the sources leave open is a setting here, so it can be backtested both ways.
See docs/superpowers/specs/2026-12-15-cisd-signal-bot-design.md for where each default comes from.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

# Timeframe codes used across the package (pandas-style).
M15, H1, H4, D1, W1 = "15min", "1h", "4h", "1D", "1W"


@dataclass(frozen=True)
class Profile:
    name: str
    key_tf: str    # timeframe of the CRT range candles, key levels and target
    cisd_tf: str   # correlating lower timeframe for the CISD confirmation
    bias_tf: str   # higher timeframe whose bias must agree (may equal key_tf)


PROFILES: dict[str, Profile] = {
    "H4": Profile("H4", H4, M15, D1),
    "D1": Profile("D1", D1, H1, W1),
    "W1": Profile("W1", W1, H4, W1),
}


@dataclass(frozen=True)
class Instrument:
    symbol: str           # e.g. EURUSD
    dukascopy_code: str   # e.g. EUR-USD
    pip: float            # price size of one pip
    spread_pips: float    # assumed average spread for backtests (verify with your broker)


INSTRUMENTS: dict[str, Instrument] = {
    "EURUSD": Instrument("EURUSD", "EUR-USD", 0.0001, 1.0),
    "GBPUSD": Instrument("GBPUSD", "GBP-USD", 0.0001, 1.4),
    "AUDUSD": Instrument("AUDUSD", "AUD-USD", 0.0001, 1.4),
    "USDCAD": Instrument("USDCAD", "USD-CAD", 0.0001, 1.8),
    "USDJPY": Instrument("USDJPY", "USD-JPY", 0.01, 1.4),
    "GBPJPY": Instrument("GBPJPY", "GBP-JPY", 0.01, 2.5),
    # Gold: Dukascopy pip value is 0.01; typical broker spreads are 20-40 of these. Verify yours.
    "XAUUSD": Instrument("XAUUSD", "XAU-USD", 0.01, 30.0),
}


@dataclass(frozen=True)
class Settings:
    # Entry model: 'crt' = CRT range candle swept into a key level, then CISD (owner's model, see
    # docs/research/crt-notes.md); 'classic' = key-level tap with market-structure bias (kept for comparison)
    model: str = "crt"
    crt_require_key_level: bool = True   # the sweep of C1 must also reach a fresh key level
    bias_mode: str = "crt"               # 'crt' = swept side decides; 'structure_too' = structure must agree
    # Techriz: a valid key level sits in premium (sells) / discount (buys) of the swing dealing range.
    # Allowed when no range is known yet.
    crt_premium_discount: bool = True

    # Market structure (Arjo: a swing is a 3-candle pattern -> 1 candle each side)
    swing_left: int = 1
    swing_right: int = 1
    require_bias_agreement: bool = True
    use_premium_discount: bool = True

    # Key levels
    use_fvg: bool = True
    use_order_blocks: bool = True
    use_swing_levels: bool = True
    use_morning_star: bool = True        # Techriz Morning Star OB (source, liquidity clear, engulf)
    fvg_types: tuple[str, ...] = ("perfect",)   # any of: perfect, breakaway, rejection
    fvg_rejection_ratio: float = 0.25

    # CISD confirmation (Techriz)
    cisd_trigger: str = "high"           # body close beyond LSC 'high' (low for sells) or 'open'
    use_substructure_break: bool = True
    cisd_max_bars: int = 16

    # Trade construction
    tp_r: float = 3.0                    # take-profit at exactly this many R (owner: 3R, no more)
    sl_buffer_pips: float = 1.0
    target_term: str = "short"           # classic room check: 'short' = nearest swing, 'intermediate' = ITH/ITL
    allow_refined_entry: bool = True
    limit_expiry_bars: int = 16          # in CISD-timeframe candles

    # Optional time filter: tuple of (start_hour, end_hour) UTC windows for the confirmation candle close
    sessions: tuple[tuple[int, int], ...] | None = None

    # Money management (backtest)
    risk_per_trade: float = 0.01
    starting_equity: float = 10_000.0

    def with_(self, **kw) -> "Settings":
        return replace(self, **kw)


DEFAULT_SETTINGS = Settings()
