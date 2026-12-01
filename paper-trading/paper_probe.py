"""Small, transparent paper-only directional probes; no exchange orders or AI vote impersonation.

This is an exploratory policy for testing paper execution, NOT a proven edge.
Only acts on a fresh, closed two-minute candle from the exact perpetual market.
"""
import math
from market_structure import plan_structural_entry

MAX_SIGNAL_AGE_MS = 180000
MAX_PRICE_CHASE_PCT = 0.035  # 0.035% signal-price drift; avoid chasing 2m scalps.

BREAKOUT = {"bullish_volume_breakout", "bearish_volume_breakdown"}
REVERSAL = {"bullish_capitulation_reversal", "bearish_exhaustion_reversal"}
FOLLOW = {"bullish_ema_pullback", "bearish_ema_pullback",
          "bullish_higher_low_continuation", "bearish_lower_high_continuation"}


def select_probe(state, setup, bars, mark, source, now_ms, utc_day):
    """(candidate, reason) using only candles closed as of this decision."""
    if source.get("market_type") != "linear_perpetual" or source.get("pair") != "XAUTUSDT":
        return None, "not_verified_xaut_perpetual"
    held = [p for p in (state.get("position"), state.get("hedge_position")) if p]
    if len(held) >= 2:
        return None, "both_paper_sides_already_open"
    occupied_sides = {p["side"] for p in held}
    stopped = state.get("last_stop_exit") or {}
    stopped_at = stopped.get("at_ms")
    if (isinstance(stopped_at, (int, float))
            and 0 <= now_ms - stopped_at < 4 * 60 * 1000):
        return None, "stop_exit_reentry_cooldown_4m"
    if not math.isfinite(mark) or mark <= 0 or len(bars) < 21:
        return None, "invalid_mark_or_insufficient_bars"
    signal_time = setup.get("last_closed_candle")
    if not isinstance(signal_time, (int, float)) or bars[-1]["time"] != signal_time:
        return None, "unmatched_signal_candle"
    close_time = signal_time + 120000
    if now_ms < close_time or now_ms - close_time > MAX_SIGNAL_AGE_MS:
        return None, "stale_or_unclosed_signal"
    signal_close = bars[-1]["close"]
    if abs(mark / signal_close - 1) * 100 > MAX_PRICE_CHASE_PCT:
        return None, "price_moved_too_far_since_signal"
    prior = bars[-21:-1]
    range_pct = 100 * (max(b["high"] for b in prior) -
                       min(b["low"] for b in prior)) / mark
    latest = bars[-1]
    candle_range = max(1e-9, latest["high"] - latest["low"])
    body_fraction = abs(latest["close"] - latest["open"]) / candle_range
    candidates = setup.get("candidates") or []
    available = {x.get("side") for x in candidates if x.get("side") in ("BUY", "SELL")}
    if len(available) > 1:
        return None, "conflicting_directions"
    ema9, ema21 = setup.get("ema9"), setup.get("ema21")
    last_structural_rejection = None
    ordered = sorted(candidates, key=lambda c:
                     (c.get("pattern") in BREAKOUT,
                      c.get("pattern") in REVERSAL,
                      float(c.get("relative_volume") or 0)), reverse=True)
    for candidate in ordered:
        side = candidate.get("side")
        kind = candidate.get("pattern")
        if side not in ("BUY", "SELL"):
            continue
        if ("LONG" if side == "BUY" else "SHORT") in occupied_sides:
            continue
        price, invalid = candidate.get("price"), candidate.get("invalidation_level")
        if not all(isinstance(x, (int, float)) and math.isfinite(x) for x in (price, invalid)):
            continue
        if not (invalid < price if side == "BUY" else invalid > price):
            continue
        # A probe must still be moving in the signal direction at the later observed mark.
        if (side == "BUY" and mark < signal_close * 0.9995) or (side == "SELL" and mark > signal_close * 1.0005):
            continue
        vol = float(candidate.get("relative_volume") or 0)
        # Pattern plus independent directional candle or EMA confirmation.
        bullish = side == "BUY"
        candle_confirms = body_fraction >= 0.25 and (latest["close"] > latest["open"] if bullish else latest["close"] < latest["open"])
        trend_confirms = isinstance(ema9, (int, float)) and isinstance(ema21, (int, float)) and (ema9 > ema21 if bullish else ema9 < ema21)
        volume_confirms = vol >= 1.0
        confirmations = [name for name, ok in (("directional_candle", candle_confirms), ("ema_trend", trend_confirms), ("relative_volume", volume_confirms)) if ok]
        # Opposite-side paper entries require two independent evidence families:
        # a solitary EMA/candle signal must not automatically hedge positions.
        # Two independent evidence families are required on both flat-account
        # entries and opposite-side legs; one candle shape alone is not an edge.
        required = 2
        if kind not in BREAKOUT | REVERSAL | FOLLOW or len(confirmations) < required:
            continue
        plan, plan_reason = plan_structural_entry(candidate, bars, mark, vol)
        if plan is None:
            last_structural_rejection = plan_reason
            continue
        category = "experimental_" + kind
        return {"confirmations": confirmations, "side": side, "pattern": kind,
                "category": category, "signal_time": signal_time,
                "signal_price": price, "relative_volume": vol,
                "prior_range_pct": round(range_pct, 4),
                "stop_plan": plan_reason, **plan}, "qualified_directional_paper_probe"
    if last_structural_rejection:
        return None, "structural_entry_rejected:" + last_structural_rejection
    return None, "no_opposite_side_setup_confirmed" if held else "no_confirmed_directional_paper_probe"
