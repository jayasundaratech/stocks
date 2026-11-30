"""Small, transparent paper-only directional probes; no exchange orders or AI vote impersonation.

This is an exploratory policy for testing paper execution, NOT a proven edge.
Only acts on a fresh, closed two-minute candle from the exact perpetual market.
"""
import math

MAX_PROBES_PER_UTC_DAY = 4
MIN_PROBE_GAP_MS = 20 * 60 * 1000
MAX_SIGNAL_AGE_MS = 180000
MAX_PRICE_CHASE_PCT = 0.10
MIN_LOOKBACK_RANGE_PCT = 0.30

BREAKOUT = {"bullish_volume_breakout", "bearish_volume_breakdown"}
REVERSAL = {"bullish_capitulation_reversal", "bearish_exhaustion_reversal"}
FOLLOW = {"bullish_ema_pullback", "bearish_ema_pullback",
          "bullish_higher_low_continuation", "bearish_lower_high_continuation"}


def select_probe(state, setup, bars, mark, source, now_ms, utc_day):
    """(candidate, reason) using only candles closed as of this decision."""
    if source.get("market_type") != "linear_perpetual" or source.get("pair") != "XAUTUSDT":
        return None, "not_verified_xaut_perpetual"
    if state.get("position"):
        return None, "position_already_open"
    if state.get("paper_probe_day") == utc_day and int(state.get("paper_probe_count_today", 0)) >= MAX_PROBES_PER_UTC_DAY:
        return None, "paper_probe_daily_cap"
    if state.get("paper_probe_day") == utc_day:
        last = int(state.get("last_paper_probe_at_ms") or 0)
        if last and now_ms - last < MIN_PROBE_GAP_MS:
            return None, "paper_probe_cooldown"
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
    if range_pct < MIN_LOOKBACK_RANGE_PCT:
        return None, "recent_range_too_small_for_costs"
    latest = bars[-1]
    candle_range = max(1e-9, latest["high"] - latest["low"])
    body_fraction = abs(latest["close"] - latest["open"]) / candle_range
    if body_fraction < 0.40:
        return None, "unconvincing_signal_body"
    candidates = setup.get("candidates") or []
    available = {x.get("side") for x in candidates if x.get("side") in ("BUY", "SELL")}
    if len(available) > 1:
        return None, "conflicting_directions"
    ema9, ema21 = setup.get("ema9"), setup.get("ema21")
    ordered = sorted(candidates, key=lambda c:
                     (c.get("pattern") in BREAKOUT,
                      c.get("pattern") in REVERSAL,
                      float(c.get("relative_volume") or 0)), reverse=True)
    for candidate in ordered:
        side = candidate.get("side")
        kind = candidate.get("pattern")
        if side not in ("BUY", "SELL"):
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
        if kind in BREAKOUT and vol >= 1.2:
            category = "volume_breakout"
        elif kind in REVERSAL and vol >= 1.4:
            category = "two_candle_reversal"
        elif (kind in FOLLOW and vol >= 1.5 and
              sum(x.get("side") == side and x.get("pattern") in FOLLOW for x in candidates) >= 2 and
              isinstance(ema9, (float, int)) and isinstance(ema21, (float, int)) and
              (ema9 > ema21 if side == "BUY" else ema9 < ema21)):
            category = "high_volume_trend_continuation"
        else:
            continue
        return {"side": side, "pattern": kind, "category": category,
                "signal_time": signal_time, "signal_price": price,
                "relative_volume": vol, "prior_range_pct": round(range_pct, 4)}, "qualified_directional_paper_probe"
    return None, "no_confirmed_directional_paper_probe"
