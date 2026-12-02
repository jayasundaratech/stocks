"""Out-of-sample monitoring of missed XAUT paper-entry candidates.

Never creates orders or changes consensus. Forward returns are populated only
after the corresponding price candle has closed. Signal-close hypothetical
entries are optimistic and must NOT be reported as executable trades/P&L.
"""
import math

HORIZONS = (5, 15, 30)
ROUNDTRIP_COST_PCT = 0.12
STOP_PCT = 0.3
MAX_LOG = 120


def record_review(state, setup_review, agent_votes, decision, outcome, reason):
    """Record what was known when the decision was made."""
    entries=[]
    for candidate in setup_review.get("candidates", []):
        if candidate.get("side") not in ("BUY", "SELL"):
            continue
        entries.append({
            "pattern": candidate.get("pattern"),
            "side": candidate["side"],
            "reference_price": candidate.get("price"),
            "relative_volume": candidate.get("relative_volume"),
            "invalidation": candidate.get("invalidation_level"),
            "future_observations": {},
        })
    audit={
        "signal_candle": setup_review.get("last_closed_candle"),
        "signal_closed_at": (setup_review["last_closed_candle"]+120000
                             if setup_review.get("last_closed_candle") is not None else None),
        "entries": entries,
        "agent_votes": [
            {"agent": "Trader", "stance": x.get("stance"),
             "confidence": x.get("confidence")}
            for x in agent_votes if x.get("agent") == "Trader"],
        "agent_findings": [
            {"role": x.get("agent"), "macro_bias": x.get("macro_bias"),
             "opportunity_side": x.get("opportunity_side"),
             "validation_result": x.get("validation_result")}
            for x in agent_votes],
        "decision": decision, "outcome": outcome,
        "reason": str(reason or "")[:240],
    }
    log=state.setdefault("entry_audit_history",[])
    log.append(audit)
    state["entry_audit_history"]=log[-MAX_LOG:]


def evaluate_matured_reviews(state, minutes):
    """Append only newly matured 5/15/30m mark-to-market observations.

    Candles must be completed 1m bars already verified by market_data.py.
    If a gap exists between signal and horizon, do not report an outcome.
    """
    by_close={bar["time"]+60000:bar for bar in minutes}
    for review in state.get("entry_audit_history", []):
        start=review.get("signal_closed_at")
        if not start or start not in by_close:
            continue
        for entry in review.get("entries", []):
            price=entry.get("reference_price")
            side=entry.get("side")
            if not isinstance(price,(float,int)) or not math.isfinite(price) or price<=0 or side not in ("BUY","SELL"):
                continue
            sign=1 if side=="BUY" else -1
            observations=entry.setdefault("future_observations",{})
            for horizon in HORIZONS:
                label=str(horizon)+"m"
                if label in observations:
                    continue
                close_at=start+horizon*60000
                end=by_close.get(close_at)
                if not end:
                    continue
                path=[by_close.get(start+offset*60000) for offset in range(1,horizon+1)]
                if any(b is None for b in path):
                    continue
                raw_pct=100*(end["close"]/price-1)*sign
                # A touched stop blocks a hindsight 'winner' classification.
                stop=price*(1-STOP_PCT/100 if sign==1 else 1+STOP_PCT/100)
                touched=any((b["low"]<=stop if sign==1 else b["high"]>=stop)
                            for b in path)
                observations[label]={
                    "directional_mark_pct": round(raw_pct,4),
                    "after_estimated_costs_pct": round(raw_pct-ROUNDTRIP_COST_PCT,4),
                    "fixed_protective_stop_touched": touched,
                    "evaluation_only": True,
                }
    return state.get("entry_audit_history", [])
