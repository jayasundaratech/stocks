"""Causal multi-timeframe historical oscillator pattern research, paper-only.

Analyze actual historical 5-minute leads followed by closed 3m/2m oscillator
responses, with contextual 15m/30m momentum, candle structure and volume.
No future observation is permitted in an event's signal or context. Historical
outcomes are attached ONLY after the corresponding future closes exist.
This is deterministic pattern research, not adaptive model retraining.
"""
import bisect
import math
from oscillators import aggregate_closed, rsi_series, stoch_rsi_series

FRAMES=(2,3,5,15,30)
FOLLOW_MINUTES=15
OUTCOME_MINUTES=(5,15,30)
MAX_EVENTS=16
MAX_ANALOGS=5


def timeline(bars, frame, now_ms):
    """Build closed-bar RSI/StochRSI history with absolute close timestamps."""
    length=frame*60000
    cut=(now_ms//60000)*60000
    ordered=sorted((b for b in bars if b["time"]+length<=cut),key=lambda b:b["time"])
    ordered=list({b["time"]:b for b in ordered}.values())
    result=[]
    if not ordered:
        return result
    rs=rsi_series([b["close"] for b in ordered])
    ks,ds=stoch_rsi_series(rs)
    for i,b in enumerate(ordered):
        if i and b["time"]-ordered[i-1]["time"]!=length:
            # Reset warmup across gaps instead of joining disconnected sequences.
            return timeline(ordered[i:],frame,now_ms)
        if any(x is None for x in (rs[i],ks[i],ds[i])):
            continue
        prior=result[-1] if result else None
        k,d=ks[i],ds[i]
        r=rs[i]
        cross=("bullish" if prior and prior["k"]<=prior["d"] and k>d else
               "bearish" if prior and prior["k"]>=prior["d"] and k<d else None)
        prior_volumes=[x["volume"] for x in ordered[max(0,i-10):i]]
        base_volume=sum(prior_volumes)/len(prior_volumes) if prior_volumes else None
        width=max(b["high"]-b["low"],1e-12)
        result.append({"time":b["time"]+length,"rsi":round(r,2),
                       "k":round(k,2),"d":round(d,2),"cross":cross,
                       "zone":"oversold" if max(k,d)<=20 else
                              "overbought" if min(k,d)>=80 else "mid",
                       "price":b["close"],"volume":b["volume"],
                       "relative_volume":round(b["volume"]/base_volume,2) if base_volume and base_volume>0 else None,
                       "upper_wick":round((b["high"]-max(b["open"],b["close"]))/width,2),
                       "lower_wick":round((min(b["open"],b["close"])-b["low"])/width,2),
                       "bearish_candle":b["close"]<b["open"],
                       "high":b["high"],"low":b["low"],
                       "open":b["open"]})
    return result


def _before(history,t):
    """Latest oscillator snapshot at or BEFORE t (never future bars)."""
    times=[v["time"] for v in history]
    idx=bisect.bisect_right(times,t)-1
    return history[idx] if idx>=0 else None


def _events(history):
    """5m completed-candle leading events, beyond simple overbought readings."""
    out=[]
    for i in range(1,len(history)):
        before,now=history[i-1],history[i]
        event=None
        if now["cross"]:
            extreme=(before["zone"] in ("overbought","oversold") or
                     now["zone"] in ("overbought","oversold"))
            event=(now["cross"], "extreme_cross" if extreme else "midrange_cross")
        elif before["zone"]=="oversold" and now["zone"]!="oversold" and now["k"]>before["k"]:
            event=("bullish","oversold_exit")
        elif before["zone"]=="overbought" and now["zone"]!="overbought" and now["k"]<before["k"]:
            event=("bearish","overbought_exit")
        elif before["rsi"]<50<=now["rsi"]:
            event=("bullish","rsi50_reclaim")
        elif before["rsi"]>50>=now["rsi"]:
            event=("bearish","rsi50_rejection")
        if event:
            out.append((now,event[0],event[1]))
    return out


def _followers(lead,side,history):
    """Track what actually happened after a 5m close, chronologically."""
    matches=[]
    for point in history:
        if point["time"]<lead["time"]:
            continue
        if point["time"]>lead["time"]+FOLLOW_MINUTES*60000:
            break
        if point["cross"]==side:
            matches.append({"at":point["time"],"signal":side+"_cross",
                            "rsi":point["rsi"],"k":point["k"],"d":point["d"]})
    return matches[:2]


def _follow_trajectory(lead_time, history, observed_until):
    """What 2m/3m RSI, %K and %D did AFTER the 5m leading event.

    For active events, never substitute a future bar that has not closed.
    """
    start=_before(history,lead_time)
    horizon=min(observed_until,lead_time+FOLLOW_MINUTES*60000)
    end=_before(history,horizon)
    if start is None or end is None or end["time"]<start["time"]:
        return {"status":"unavailable"}
    return {"status":"observed",
            "start_at":start["time"],"end_at":end["time"],
            "rsi_start":start["rsi"],"rsi_end":end["rsi"],
            "k_start":start["k"],"k_end":end["k"],
            "d_start":start["d"],"d_end":end["d"],
            "rsi_delta":round(end["rsi"]-start["rsi"],2),
            "k_delta":round(end["k"]-start["k"],2),
            "d_delta":round(end["d"]-start["d"],2),
            "fully_observed":observed_until>=lead_time+FOLLOW_MINUTES*60000}


def _trend_context(at,history):
    sample=_before(history,at)
    if not sample:
        return {"status":"no_closed_data"}
    return {"time":sample["time"],"rsi":sample["rsi"],
            "k":sample["k"],"d":sample["d"],"zone":sample["zone"]}


def _outcomes(event,minute_by_end,observed_until):
    """Measure AFTER the lead signal, never as part of entry evidence."""
    entry=minute_by_end.get(event["time"])
    if entry is None:
        return {"status":"no_1m_entry_bar"}
    outcomes={}
    for horizon in OUTCOME_MINUTES:
        t=event["time"]+horizon*60000
        if t>observed_until:
            continue
        bar=minute_by_end.get(t)
        if bar is None:
            continue
        move=100*(bar["close"]/entry["close"]-1)
        signed=move*(1 if event["direction"]=="bullish" else -1)
        outcomes[str(horizon)+"m"]={"directional_return_pct":round(signed,3),
                                    "price_return_pct":round(move,3)}
    return {"status":"measured" if outcomes else "not_mature",
            "entry_time":event["time"],"horizons":outcomes}


def study_historical_sequences(minutes,now_ms,native_frames=None,source="verified_XAUTUSDT"):
    """Return bounded multi-timeframe historical sequences, timing and outcomes.

    Uses the SAME verified exchange. A setup at T only sees signals/context
    closed by T; 3m and 2m responses AFTER T are labeled as subsequent events.
    For a live lead, those responses are pending, not guessed. Outcomes are
    historical research labels and NEVER enter the live agent consensus as facts
    about an uncompleted trade.
    """
    native_frames=native_frames or {}
    cut=(now_ms//60000)*60000
    frames={}
    for frame in FRAMES:
        bars=native_frames.get(frame)
        if bars is None:
            bars=aggregate_closed(minutes,frame,now_ms)
        frames[frame]=timeline(bars,frame,now_ms)
    # The same-venue one-minute history controls what outcomes can be measured.
    usable=sorted((b for b in minutes if b["time"]+60000<=cut),key=lambda b:b["time"])
    minute_by_end={b["time"]+60000:b for b in usable}
    if not usable or not frames[5]:
        return {"status":"insufficient_history","source":source,"events":[],
                "history_sizes":{str(x)+"m":len(frames[x]) for x in FRAMES}}
    observed_until=usable[-1]["time"]+60000
    leads=_events(frames[5])
    records=[]
    for lead,direction,family in leads[-MAX_EVENTS:]:
        side="SELL" if direction=="bearish" else "BUY"
        # Only true completed 3m and 2m confirmations from later candles.
        full_followers={}
        follow_closed_until=min(observed_until,lead["time"]+FOLLOW_MINUTES*60000)
        for frame in (3,2):
            after=[e for e in _followers(lead,direction,frames[frame])
                   if e["at"]<=follow_closed_until]
            full_followers[str(frame)+"m"]=after
        # What was already knowable at the precise 5m lead close?
        at_lead={}
        for frame in (2,3,15,30):
            at_lead[str(frame)+"m"]=_trend_context(lead["time"],frames[frame])
        follow_changes={tf:_follow_trajectory(lead["time"],frames[int(tf[0])],observed_until)
                        for tf in ("3m","2m")}
        aligned=sum(bool(full_followers[f]) for f in ("3m","2m"))
        event={"time":lead["time"],"direction":direction,"side":side,
               "family":family,
               "lead":{"rsi":lead["rsi"],"k":lead["k"],"d":lead["d"],
                       "zone":lead["zone"],"price":round(lead["price"],4),
                       "relative_volume":lead["relative_volume"],
                       "upper_wick":lead["upper_wick"],
                       "lower_wick":lead["lower_wick"],
                       "bearish_candle":lead["bearish_candle"]},
               "context_at_lead":at_lead,
               "followers_after_lead":full_followers,
               "follower_momentum_change":follow_changes,
               "confirmation_count":aligned,
               "follow_window_completed":observed_until>=lead["time"]+FOLLOW_MINUTES*60000}
        event["historical_outcome"]=_outcomes(event,minute_by_end,observed_until)
        records.append(event)
    if not records:
        return {"status":"no_leading_events","source":source,"events":[],
                "history_sizes":{str(x)+"m":len(frames[x]) for x in FRAMES}}
    latest=records[-1]
    # A historical event is NOT a current setup when it is hours old.
    lead_age_minutes=max(0,(observed_until-latest["time"])//60000)
    # Comparable completed sequences use the SAME leading direction/family,
    # have a mature 15m outcome and predate the most recent event.
    analogs=[r for r in records[:-1] if r["side"]==latest["side"] and
             r["family"]==latest["family"] and
             "15m" in r["historical_outcome"].get("horizons",{})]
    analogs=analogs[-MAX_ANALOGS:]
    signed=[x["historical_outcome"]["horizons"]["15m"]["directional_return_pct"]
            for x in analogs]
    summary={"sample_size":len(signed),
             "mean_15m_directional_return_pct":round(sum(signed)/len(signed),3) if signed else None,
             "positive_15m_count":sum(x>0 for x in signed),
             "interpretation":"Small retrospective sample, not validated predictive performance"}
    return {"status":"ok","source":source,"lead_timeframe":"5m",
            "followers":["3m","2m"],"context_timeframes":["15m","30m"],
            "as_of":observed_until,
            "latest_lead_age_minutes":lead_age_minutes,
            "latest_lead_actionable_now":lead_age_minutes<=5,
            "history_sizes":{str(x)+"m":len(frames[x]) for x in FRAMES},
            "events":records[-8:],"latest_event":latest,
            "matched_historical_examples":analogs[-3:],
            "historical_sample":summary,
            "note":"Follow-up and outcomes are labeled post-event; never enter a past trade with hindsight"}
