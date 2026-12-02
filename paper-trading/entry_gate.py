"""Cost-aware two-minute signal prefilter for the XAUT paper AI agents.

The market-data scanner ALWAYS runs on each completed 2-minute candle.
This module only chooses whether a four-agent discussion is worth spending
tokens on. It never opens trades, bypasses protective stops, or lowers agent
consensus and position-risk constraints.
"""
import datetime as dt
import math

# Proactive market scouting even without a predefined scanner pattern.
# Fifteen minutes between costly AI cycles when there is no setup.
# Per-day API budget/cooldown still applies; only paper entries are possible.
IDLE_REVIEW_MINUTES = 15


def oscillator_support(frames, side):
    a = frames.get("2m", {})
    b = frames.get("3m", {})
    if a.get("status") != "ok" or b.get("status") != "ok":
        return False
    try:
        rsi_now = float(a["rsi14"])
        rsi_prior = float(a["rsi_previous"])
        k3, d3 = float(b["stoch_k"]), float(b["stoch_d"])
    except (KeyError, TypeError, ValueError):
        return False
    if not all(math.isfinite(x) for x in (rsi_now, rsi_prior, k3, d3)):
        return False
    if side == "BUY":
        return rsi_now > rsi_prior and k3 > d3
    if side == "SELL":
        return rsi_now < rsi_prior and k3 < d3
    return False


def should_review_with_ai(setup, frames, position, last_ai_review_at, now):
    """Return (call_agents, reason). No future market data is used."""
    if position:
        return True, "active_position_requires_ai_review"

    candidates = setup.get("candidates", [])
    for entry in candidates:
        if entry.get("side") not in ("BUY", "SELL"):
            continue
        try:
            vol = float(entry.get("relative_volume") or 0)
        except (ValueError, TypeError):
            vol = 0
        if not math.isfinite(vol) or vol < 0:
            vol = 0
        pattern = str(entry.get("pattern") or "")
        # Volume-confirmed breakouts and sharp capitulation reversals already
        # passed quantitative candle-body and relative-volume constraints.
        if vol >= 1.2 and any(x in pattern for x in ("volume_breakout","volume_breakdown",
                                                       "capitulation_reversal","exhaustion_reversal")):
            return True, "fresh_volume_confirmed_price_action"
        # The agents still decide whether lower-volume VWAP/EMA rejections are
        # actionable; this screening step is deliberately more permissive.
        if vol >= 0.8:
            return True, "fresh_candidate_with_meaningful_volume"
        if vol >= 0.5 and oscillator_support(frames, entry["side"]):
            return True, "candidate_with_aligned_2m_3m_momentum"

    # A sharp oscillator turn can precede a confirmed wick/EMA/VWAP pattern.
    current = frames.get("2m", {})
    relvol = setup.get("relative_volume")
    try:
        volume = float(relvol)
    except (ValueError, TypeError):
        volume = 0
    signals = current.get("signals") or []
    if current.get("status") == "ok" and math.isfinite(volume) and volume >= 1.2:
        if ("stoch_bullish_cross_near_oversold" in signals and
                oscillator_support(frames, "BUY")):
            return True, "oversold_momentum_turn_on_strong_volume"
        if ("stoch_bearish_cross_near_overbought" in signals and
                oscillator_support(frames, "SELL")):
            return True, "overbought_momentum_turn_on_strong_volume"

    if not last_ai_review_at:
        return True, "first_ai_review"
    try:
        last = dt.datetime.fromisoformat(last_ai_review_at)
        if last.tzinfo is None:
            return True, "invalid_last_review_timestamp"
        minutes = (now - last).total_seconds() / 60
    except (ValueError, TypeError):
        return True, "invalid_last_review_timestamp"
    if minutes >= IDLE_REVIEW_MINUTES:
        return True, "periodic_full_market_review"
    return False, "no_recent_confirmed_or_momentum_aligned_candidate"


def append_scan(state, now, candle_time, called, reason, setup):
    state["last_scan_candle"] = candle_time
    state["last_scanned_at"] = now.isoformat()
    state["last_scanner_decision"] = {
        "at": now.isoformat(), "candle_time": candle_time,
        "agents_called": bool(called), "reason": reason,
        "patterns": [{"pattern": c.get("pattern"), "side": c.get("side"),
                      "relative_volume": c.get("relative_volume")}
                     for c in setup.get("candidates", [])[:8]],
    }
    recent = state.setdefault("scanner_history", [])
    recent.append(state["last_scanner_decision"])
    state["scanner_history"] = recent[-120:]
