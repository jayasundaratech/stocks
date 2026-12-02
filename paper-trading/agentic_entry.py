"""Validate model-discovered, PAPER-only XAUT setups without a scanner pattern.

The models discover hypotheses and agree on the side; this module is an
independent, deterministic market-data and risk validation gate. No order API,
synthetic fills, future candles, or hindsight is used here.
"""
import math
from market_structure import plan_structural_entry, structure_snapshot

MAX_SIGNAL_AGE_MS = 180000
MAX_MARK_DRIFT_PCT = 0.035
FAMILIES = {"CONTINUATION", "PULLBACK", "REVERSAL", "BREAKOUT"}


def _num(v):
    return (isinstance(v, (int, float)) and not isinstance(v, bool)
            and math.isfinite(v))


def _direction_confirmed(side, family, bars, snapshot):
    latest, prev = bars[-1], bars[-2]
    bullish = side == "BUY"
    strong_candle = (latest["close"] > latest["open"] and latest["close"] > prev["close"]
                     if bullish else
                     latest["close"] < latest["open"] and latest["close"] < prev["close"])
    if not strong_candle:
        return False
    width = max(1e-9, latest["high"]-latest["low"])
    body = abs(latest["close"]-latest["open"])/width
    older = bars[-7:-1]
    if family == "BREAKOUT":
        edge = (max(x["high"] for x in bars[-21:-1]) if bullish
                else min(x["low"] for x in bars[-21:-1]))
        return (latest["close"] > edge if bullish else latest["close"] < edge) and body >= .5
    if family == "CONTINUATION":
        # Either confirmed trend alignment or a new closed structural escape.
        return (snapshot.get("ema_trend") == ("up" if bullish else "down")
                and body >= .25)
    if family == "PULLBACK":
        # Rejoin an established regime after probing previous nearby price.
        prev_high = max(x["high"] for x in older[-3:])
        prev_low = min(x["low"] for x in older[-3:])
        return (snapshot.get("ema_trend") == ("up" if bullish else "down")
                and (latest["low"] <= prev_high if bullish else latest["high"] >= prev_low)
                and body >= .25)
    if family == "REVERSAL":
        # Closed-price reversal off a recent extreme plus a meaningful wick.
        lower_wick = (min(latest["open"], latest["close"])-latest["low"])/width
        upper_wick = (latest["high"]-max(latest["open"],latest["close"]))/width
        return ((latest["low"] <= min(x["low"] for x in older) and lower_wick >= .25)
                if bullish else
                (latest["high"] >= max(x["high"] for x in older) and upper_wick >= .25))
    return False


def validate_agent_entry(finder, technician, trader, bars, mark, provenance, now_ms):
    """Return (validated_candidate, audit_reason) from independent agent work.

    A candidate is NEVER an authorization to buy leveraged crypto; this is
    for locally simulated fills controlled by the existing account risk engine.
    """
    if provenance.get("market_type") != "linear_perpetual" or provenance.get("pair") != "XAUTUSDT":
        return None, "not_verified_xaut_perpetual"
    if len(bars) < 31 or not _num(mark) or mark <= 0:
        return None, "invalid_or_insufficient_market_data"
    signal_time = bars[-1]["time"]
    if not _num(signal_time) or not 0 <= now_ms-(signal_time+120000) <= MAX_SIGNAL_AGE_MS:
        return None, "stale_or_unclosed_ai_signal"
    signal_close = bars[-1]["close"]
    if abs(mark/signal_close-1)*100 > MAX_MARK_DRIFT_PCT:
        return None, "ai_market_mark_has_chased_signal"
    side = trader.get("stance")
    if side not in ("BUY", "SELL"):
        return None, "trader_did_not_request_entry"
    expected = "LONG" if side == "BUY" else "SHORT"
    if finder.get("opportunity_side") != expected:
        return None, "finder_did_not_propose_same_side"
    if technician.get("validation_result") != "CONFIRMED" or technician.get("stance") != side:
        return None, "technical_reader_not_confirming_entry"
    proposal = finder.get("setup_proposal")
    if not isinstance(proposal, dict):
        return None, "missing_agent_discovered_structure_proposal"
    if proposal.get("side") != side:
        return None, "proposed_side_mismatch"
    family = str(proposal.get("family") or "").upper()
    if family not in FAMILIES:
        return None, "invalid_opportunity_family"
    level, invalid = proposal.get("reference_level"), proposal.get("invalidation_level")
    if not _num(level) or not _num(invalid):
        return None, "non_numeric_proposed_structure"
    if not (invalid < mark if side == "BUY" else invalid > mark):
        return None, "invalid_stop_side"
    if abs(level/mark-1)*100 > 1.0:
        return None, "reference_level_too_far_from_live_market"
    # Proposed invalidation must be grounded near previously traded prices;
    # a made-up far-away level cannot establish a backtestable stop.
    near = bars[-8:]
    lo, hi = min(b["low"] for b in near), max(b["high"] for b in near)
    view = structure_snapshot(bars[:-1], mark)
    atr = view.get("atr_2m") if view.get("status") == "ok" else None
    if not _num(atr) or atr <= 0:
        return None, "missing_causal_volatility"
    if not (lo-0.5*atr <= invalid <= hi+0.5*atr):
        return None, "invalidation_not_grounded_in_recent_candles"
    if not _direction_confirmed(side, family, bars, view):
        return None, "missing_closed_candle_directional_confirmation"
    # Reuse the audited stop/after-cost target planner already used by probes.
    # Only breakout-family price discovery is allowed without a nearby pivot.
    pattern = ("bullish_volume_breakout" if side == "BUY" else "bearish_volume_breakdown") if family=="BREAKOUT" else (
        "bullish_higher_low_continuation" if side == "BUY" else "bearish_lower_high_continuation")
    volume = float(proposal.get("relative_volume") or 0) if _num(proposal.get("relative_volume")) else 0
    if not volume:
        # Independent same-market observations, not an LLM-created ratio.
        past = bars[-11:-1]
        avg = sum(x["volume"] for x in past)/len(past)
        volume = bars[-1]["volume"]/avg if avg>0 else 0
    plan, reason = plan_structural_entry(
        {"side": side, "pattern": pattern, "invalidation_level": invalid,
         "price": signal_close}, bars, mark, volume)
    if plan is None:
        return None, "ai_structure_rejected:" + reason
    return {
        "side": side, "pattern": "agent_discovered_" + family.lower(),
        "category": "ai_agentic_paper_only", "signal_time": signal_time,
        "signal_price": signal_close, "relative_volume": round(volume, 3),
        "confirmations": ["market_finder_structure", "technical_reader_validation",
                          "trader_approval", "deterministic_geometry"],
        "finder_proposal": proposal, "stop_plan": reason, **plan,
    }, "ai_discovered_setup_validated"
