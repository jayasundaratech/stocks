"""One hundred *named hypotheses*, with explicit data readiness and rule variants.

36 are recognizable named setups; 64 are parameter-distinct experimental
implementations of 16 strategy families. They are NOT 100 validated alpha edges.
Every strategy is assessed individually. Unsupported feeds are marked UNAVAILABLE
and cannot emit synthetic signals. All orders remain simulated paper orders.
"""
from dataclasses import dataclass
from typing import Mapping

SOURCES = {
    "scalp": "https://audacity.capital/trading-guides/scalping-trading-strategies/",
    "indicators": "https://www.tradingview.com/support/solutions/43000502338-relative-strength-index-rsi/",
    "micro": "https://ninjatrader.com/trading-platform/free-trading-charts/order-flow-trading/",
    "gate": "https://www.gate.com/docs/developers/apiv4/en/futures/",
    "research": "https://www.cmegroup.com/articles/2026/moving-beyond-the-illusion-of-backtests.html",
}

@dataclass(frozen=True)
class Strategy:
    id: str
    name: str
    family: str
    rule: str
    params: Mapping[str, float]
    required_data: str
    reference: str
    status: str = "EXPERIMENTAL_UNVALIDATED"

# Matches the 36 concepts originally requested. External-data strategies
# remain visible, but do NOT invent order-book, tape or news surprise values.
ORIGINAL_36 = [
    ("EMA crossover", "trend", "ema_cross", "ohlcv"),
    ("EMA pullback", "trend", "ema_pullback", "ohlcv"),
    ("VWAP trend continuation", "trend", "vwap_trend", "ohlcv"),
    ("Higher-high/lower-low continuation", "trend", "structure", "ohlcv"),
    ("MACD momentum", "trend", "macd_cross", "ohlcv"),
    ("Parabolic SAR trend following", "trend", "psar", "ohlcv"),
    ("Support/resistance breakout", "breakout", "range_break", "ohlcv"),
    ("Opening-range breakout", "session", "session_orb", "ohlcv"),
    ("Bollinger squeeze breakout", "breakout", "bb_squeeze", "ohlcv"),
    ("Inside-bar breakout", "breakout", "inside", "ohlcv"),
    ("Flag/pennant breakout", "breakout", "flag", "ohlcv"),
    ("Breakout and retest", "breakout", "retest", "ohlcv"),
    ("Support/resistance range bounce", "range", "range_bounce", "ohlcv"),
    ("VWAP mean reversion", "range", "vwap_fade", "ohlcv"),
    ("Bollinger Band fade", "range", "bb_fade", "ohlcv"),
    ("RSI extreme reversal", "reversal", "rsi_turn", "ohlcv"),
    ("Stochastic range reversal", "range", "stoch_turn", "ohlcv"),
    ("Pivot-point bounce", "range", "pivot_bounce", "ohlcv"),
    ("RSI divergence", "reversal", "rsi_div", "ohlcv"),
    ("Stochastic divergence", "reversal", "stoch_div", "ohlcv"),
    ("False-breakout trap", "reversal", "failed_break", "ohlcv"),
    ("Liquidity sweep and reclaim", "reversal", "sweep", "ohlcv"),
    ("Exhaustion-volume reversal", "reversal", "exhaustion", "ohlcv"),
    ("Double-top/bottom reversal", "reversal", "double", "ohlcv"),
    ("Order-book imbalance", "orderflow", "book_imbalance", "orderbook"),
    ("Tape-reading momentum", "orderflow", "tape", "trades"),
    ("Footprint delta imbalance", "orderflow", "footprint", "footprint"),
    ("Absorption reversal", "orderflow", "absorption", "footprint"),
    ("Cumulative-volume-delta divergence", "orderflow", "cvd_div", "trades"),
    ("Volume-profile rejection", "orderflow", "profile", "price_volume_profile"),
    ("News momentum continuation", "events", "news_momentum", "verified_news_event"),
    ("News-spike fade", "events", "news_fade", "verified_news_event"),
    ("London opening-range breakout", "session", "london_orb", "ohlcv"),
    ("New York opening-range breakout", "session", "newyork_orb", "ohlcv"),
    ("Asian-range liquidity sweep", "session", "asia_sweep", "ohlcv"),
    ("Funding-window microstructure scalp", "events", "funding", "funding_rate"),
]

# Every additional strategy is a distinguishable parameter configuration of
# executable OHLCV logic, not a falsely claimed new economic principle.
# Four settings per family = 64, plus the 36 canonical named setups = 100.
VARIANTS = [
    ("EMA crossover", "trend", "ema_cross", "fast", [4, 6, 8, 12], "slow", [10, 15, 21, 30]),
    ("EMA pullback", "trend", "ema_pullback", "fast", [5, 7, 10, 12], "slow", [13, 20, 24, 34]),
    ("VWAP reclaim", "trend", "vwap_trend", "fast", [5, 8, 11, 13], "slow", [14, 18, 26, 34]),
    ("Donchian breakout", "breakout", "range_break", "lookback", [6, 9, 14, 24], "volume_min", [0.65, 0.8, 1.0, 1.3]),
    ("Range breakout", "breakout", "range_break", "lookback", [8, 12, 18, 30], "volume_min", [1.0, 1.2, 1.4, 1.6]),
    ("Bollinger squeeze", "breakout", "bb_squeeze", "lookback", [12, 16, 20, 26], "band", [1.4, 1.6, 1.8, 2.0]),
    ("Bollinger fade", "range", "bb_fade", "lookback", [12, 16, 20, 28], "band", [1.35, 1.55, 1.8, 2.0]),
    ("Keltner channel", "breakout", "keltner", "lookback", [12, 16, 20, 26], "band", [0.9, 1.1, 1.35, 1.6]),
    ("RSI reversal", "reversal", "rsi_turn", "rsi_period", [5, 7, 9, 14], "threshold", [25, 28, 30, 33]),
    ("Stochastic crossover", "range", "stoch_turn", "lookback", [5, 9, 14, 21], "threshold", [15, 20, 25, 30]),
    ("MACD shift", "trend", "macd_cross", "fast", [4, 6, 8, 10], "slow", [13, 17, 21, 26]),
    ("CCI reversal", "reversal", "cci_turn", "lookback", [8, 12, 16, 20], "threshold", [75, 90, 100, 120]),
    ("Williams %R reversal", "reversal", "williams_turn", "lookback", [7, 10, 14, 21], "threshold", [10, 15, 20, 25]),
    ("OBV momentum", "volume", "obv_confirm", "lookback", [4, 6, 9, 14], "volume_min", [0.7, 0.9, 1.1, 1.3]),
    ("Breakout retest", "breakout", "retest", "lookback", [5, 8, 12, 20], "tolerance_atr", [0.18, 0.25, 0.35, 0.45]),
    ("Closed-bar micro momentum", "momentum", "micro_momentum", "lookback", [1, 2, 3, 4], "min_body", [0.08, 0.12, 0.18, 0.25]),
]

def build_catalog():
    result = []
    for name, family, rule, required_data in ORIGINAL_36:
        result.append(Strategy(
            id="S" + str(len(result) + 1).zfill(3), name=name, family=family,
            rule=rule, params={}, required_data=required_data,
            reference=SOURCES["micro"] if required_data in (
                "orderbook", "trades", "footprint", "price_volume_profile") else
                SOURCES["scalp"],))
    for label, family, rule, a, vals_a, b, vals_b in VARIANTS:
        for first, second in zip(vals_a, vals_b):
            result.append(Strategy(
                id="S" + str(len(result) + 1).zfill(3),
                name=label + " (" + str(a) + "=" + str(first) +
                     ", " + str(b) + "=" + str(second) + ")",
                family=family, rule=rule,
                params={a: first, b: second},
                required_data="ohlcv",
                reference=SOURCES["scalp"],))
    if len(result) != 100 or len({r.id for r in result}) != 100 or len({r.name for r in result}) != 100:
        raise AssertionError("Strategy catalog must have exactly 100 unique identities")
    return tuple(result)

CATALOG = build_catalog()
BY_ID = {s.id: s for s in CATALOG}

def coverage_summary(extra_data=None):
    available = set(extra_data or ())
    available.add("ohlcv")
    counted = {name: sum(x.required_data == name for x in CATALOG)
               for name in sorted({s.required_data for s in CATALOG})}
    return {
        "registered": len(CATALOG),
        "executable_with_current_data": sum(s.required_data in available for s in CATALOG),
        "waiting_for_verified_data": sum(s.required_data not in available for s in CATALOG),
        "required_data_counts": counted,
        "unavailable_strategies": [
            {"id": s.id, "name": s.name, "requires": s.required_data}
            for s in CATALOG if s.required_data not in available],
        "method_note": "36 named methods plus 64 parameterized variations; all experimental, not proven profitable.",
    }
