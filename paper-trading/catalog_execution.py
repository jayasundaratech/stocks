"""Conservative execution geometry for unvalidated MULTI-STRATEGY paper probes.

Unlike a vote tally, a signal is a real, dated candle condition from the
strategy scanner. A directional target is an explicitly hypothetical ATR
projection, NOT verified future liquidity and NOT evidence of likely profits.
Only the existing account engine performs fills and risk sizing.
"""
import math
from collections import Counter

from market_structure import modeled_reward_to_risk, structure_snapshot

MAX_AGE_MS = 180000
MAX_CHASE_PCT = 0.10
MIN_STOP_PCT = 0.17
MAX_STOP_PCT = 0.85
MIN_MODELED_NET_RR = 0.70

def _finite(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)

def select_catalog_probe(state, strategies, closed_2m, mark, provenance, now_ms):
    """Return at most ONE paper opportunity + auditable rejection histogram."""
    audit = {"result":"not_evaluated","examined":0,"eligible":0,
             "rejections":{},"top": [],"candidate":None}
    def fail(reason):
        reasons[reason]+=1
    reasons=Counter()
    if provenance.get("market_type")!="linear_perpetual" or provenance.get("pair")!="XAUTUSDT":
        audit["result"]="not_exact_xaut_futures"
        return None,audit
    if len(closed_2m)<45 or not _finite(mark) or mark<=0:
        audit["result"]="invalid_market_data"
        return None,audit
    if not 0<=now_ms-(closed_2m[-1]["time"]+120000)<=MAX_AGE_MS:
        audit["result"]="signal_not_fresh_closed_two_minute"
        return None,audit
    if abs(mark/closed_2m[-1]["close"]-1)*100>MAX_CHASE_PCT:
        audit["result"]="mark_chased_closed_signal"
        return None,audit
    last_stop=(state.get("last_stop_exit") or {}).get("at_ms")
    if _finite(last_stop) and 0<=now_ms-last_stop<4*60*1000:
        audit["result"]="protective_post_stop_cooldown"
        return None,audit
    held=[p for p in (state.get("position"),state.get("hedge_position")) if p]
    if len(held)>=2:
        audit["result"]="portfolio_slots_full"
        return None,audit
    sides={p["side"] for p in held}
    snapshot=structure_snapshot(closed_2m[:-1], mark)
    if snapshot.get("status")!="ok":
        audit["result"]="no_prior_closed_structure"
        return None,audit
    atr=snapshot["atr_2m"]
    if not _finite(atr) or atr<=0:
        audit["result"]="no_observed_volatility"
        return None,audit
    chosen=None
    # Strategy scores rank SEARCH order, NOT expected reward probability.
    for candidate in sorted(strategies, key=lambda x:(-x.get("score",0),x["strategy_id"])):
        audit["examined"]+=1
        side=candidate.get("side")
        if side not in ("BUY","SELL") or candidate.get("time")!=closed_2m[-1]["time"]:
            fail("wrong_direction_or_candle");continue
        if ("LONG" if side=="BUY" else "SHORT") in sides:
            fail("same_side_already_open");continue
        reference, invalid=candidate.get("reference_level"),candidate.get("invalidation_level")
        if not _finite(reference) or not _finite(invalid):
            fail("non_numeric_evidence");continue
        direction=1 if side=="BUY" else -1
        if direction*(mark-invalid)<=0:
            fail("invalidation_wrong_side");continue
        # Preserve observed structural level; no arbitrary stop narrowing.
        distance=max(abs(mark-invalid)+0.10*atr, 0.85*atr,
                     mark*MIN_STOP_PCT/100)
        pct=distance/mark*100
        if pct>MAX_STOP_PCT:
            fail("structural_stop_too_wide");continue
        stop=mark-direction*distance
        pivot=snapshot["resistance"] if side=="BUY" else snapshot["support"]
        # Do not use a nearby confirmed barrier as if it weren't there.
        if _finite(pivot) and direction*(pivot-mark)>0:
            objective=pivot
            basis="confirmed_opposing_pivot"
        else:
            # Explicit research hypothesis: volatility projection, NOT an
            # actual observed liquidity target or a profit guarantee.
            objective=mark+direction*max(4.0*atr, 1.9*distance)
            basis="hypothetical_atr_projection_unvalidated"
        rr=modeled_reward_to_risk(side,mark,stop,objective)
        if rr is None or rr["net_reward_to_risk"]<MIN_MODELED_NET_RR:
            fail("modelled_net_reward_risk_too_low");continue
        # Suppress tiny-body flat candles without assuming a fixed trend.
        signal=closed_2m[-1]
        body=abs(signal["close"]-signal["open"])/max(1e-8,signal["high"]-signal["low"])
        if body<.12:
            fail("weak_closed_signal_candle");continue
        planned={**candidate,
                 "initial_stop":round(stop,6),
                 "stop_distance_pct":round(pct,4),
                 "strategy_id":candidate["strategy_id"],
                 "stop_plan":"experimental_catalog_structural_atr",
                 "source_structure":snapshot,
                 "target_basis":basis,
                 "hypothetical_or_pivot_target":round(objective,6),
                 "modeled_after_cost_reward_risk":rr,
                 "risk_budget_fraction":0.002,
                 "note":"Research-only paper signal; projected targets are not guaranteed."}
        audit["eligible"]+=1
        audit["candidate"]={"id":candidate["strategy_id"],"name":candidate["strategy_name"],
                            "side":side,"stop":planned["initial_stop"],
                            "target_basis":basis,"net_rr":rr["net_reward_to_risk"]}
        chosen=planned
        break
    audit["rejections"]=dict(reasons)
    audit["result"]="catalog_probe_qualified" if chosen else "no_cost_aware_catalog_setup"
    audit["top"]=[{"id":x["strategy_id"],"side":x["side"],"score":x["score"]}
                  for x in strategies[:6]]
    return chosen,audit
