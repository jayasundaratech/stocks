"""Causal, closed-candle divergence exits for the paper-trading risk engine.

Confirmed pivot divergences need two right-hand CLOSED bars; they are not
predictions at pivot time. A divergence alone is not a forced exit.
"""
import math

COST_PCT = 0.12
MIN_NET_GAIN_PCT = 0.03
MAX_DIVERGENCE_AGE_BARS = 5
MIN_CONFIRMATION_AGE_BARS = 2
FRAMES = ("2m", "3m", "5m")


def confirmed_reversal_exit(position, frames, candles_2m, mark):
    """Return (decision, explanation), or (None, reason).

    Requires recent *confirmed* divergence opposite to open position, a
    closed 2m countertrend candle, oscillator improvement, and an estimated
    after-cost profitable close. Does not close on an old historical pivot.
    """
    if not position or position.get("side") not in ("LONG", "SHORT"):
        return None, "no_position"
    if len(candles_2m) < 3 or not math.isfinite(mark) or mark <= 0:
        return None, "insufficient_or_invalid_market_data"
    short = position["side"] == "SHORT"
    opposing = "bullish" if short else "bearish"
    current, previous = candles_2m[-1], candles_2m[-2]
    favorable = (current["close"] > current["open"] and
                 current["close"] > previous["close"]) if short else (
                 current["close"] < current["open"] and
                 current["close"] < previous["close"])
    if not favorable:
        return None, "no_closed_two_minute_countertrend_confirmation"

    relevant = []
    confirmations = []
    for timeframe in FRAMES:
        snapshot = frames.get(timeframe) or {}
        if snapshot.get("status") != "ok":
            continue
        period_ms = int(timeframe[:-1]) * 60000
        last_closed = snapshot.get("last_closed_candle")
        if not isinstance(last_closed, int):
            continue
        for divergence in snapshot.get("divergences", []):
            if divergence.get("type") not in (
                    opposing + "_rsi_divergence",
                    opposing + "_stoch_rsi_divergence"):
                continue
            pivots = divergence.get("pivot_times") or []
            if len(pivots) != 2 or not isinstance(pivots[-1], int):
                continue
            age = (last_closed - pivots[-1]) / period_ms
            # The pivot is not observable until two future bars confirm it;
            # very old divergences must not drive a fresh exit.
            if MIN_CONFIRMATION_AGE_BARS <= age <= MAX_DIVERGENCE_AGE_BARS:
                relevant.append({"timeframe": timeframe, "type": divergence["type"],
                                 "newer_pivot_at": pivots[-1], "age_bars": round(age, 2)})
        rsi_now = snapshot.get("rsi14")
        rsi_prev = snapshot.get("rsi_previous")
        k_now = snapshot.get("stoch_k")
        k_prev = snapshot.get("stoch_k_previous")
        d_now = snapshot.get("stoch_d")
        d_prev = snapshot.get("stoch_d_previous")
        if all(isinstance(x, (int, float)) and math.isfinite(x)
               for x in (rsi_now, rsi_prev, k_now, k_prev, d_now, d_prev)):
            improving = (rsi_now > rsi_prev and k_now > k_prev
                         if short else rsi_now < rsi_prev and k_now < k_prev)
            crossed = ("stoch_bullish_cross" if short else
                       "stoch_bearish_cross") in snapshot.get("signals", [])
            if improving or crossed:
                confirmations.append({"timeframe": timeframe, "momentum": (
                    "oscillator_recovery" if improving else "stoch_cross")})
    if not relevant:
        return None, "no_recent_confirmed_countertrend_divergence"
    # The divergence timeframe and momentum-confirmation timeframe can match
    # only when price direction also corroborates the exit. This prevents a
    # standalone oscillator crossing from taking over position management.
    if not confirmations:
        return None, "no_countertrend_rsi_stoch_momentum_confirmation"
    entry = position.get("entry")
    if not isinstance(entry, (int, float)) or not math.isfinite(entry) or entry <= 0:
        return None, "invalid_entry"
    signed_move = (entry - mark) / entry * 100 if short else (mark - entry) / entry * 100
    estimated_net = signed_move - COST_PCT
    if estimated_net < MIN_NET_GAIN_PCT:
        return None, "countertrend_warning_but_no_estimated_net_profit"
    return {
        "exit": True,
        "direction": opposing,
        "confirmed_divergences": relevant,
        "momentum_confirmations": confirmations,
        "confirmed_two_minute_candle": current["time"],
        "estimated_net_price_pct": round(estimated_net, 4),
        "cause": "recent_confirmed_divergence_plus_price_and_oscillator_reversal",
    }, "confirmed_countertrend_divergence_exit"
