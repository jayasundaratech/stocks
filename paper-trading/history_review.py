"""Causal historical oscillator/price-pattern review for XAUT paper agents.

Five-minute setups are compared with earlier completed five-minute setups,
including *as-of-that-time* 2m/3m RSI/StochRSI behavior. Forward outcomes are
measured only for matured historical examples. These are not trade returns.
"""
from collections import Counter
from oscillators import aggregate_closed, rsi_series, stoch_rsi_series

TIMEFRAMES = (2, 3, 5)
HORIZONS = (15, 30)
MAX_EXAMPLES = 3


def _state(minutes, timeframe, end_ms):
    """Only candles already fully closed at end_ms can enter the feature vector."""
    bars = aggregate_closed(minutes, timeframe, end_ms)
    if len(bars) < 36:
        return None
    closes = [x["close"] for x in bars]
    rsi = rsi_series(closes)
    k, d = stoch_rsi_series(rsi)
    if any(x is None for x in (rsi[-1], rsi[-2], k[-1], k[-2], d[-1], d[-2])):
        return None
    current = bars[-1]
    previous = bars[-2]
    if end_ms - (current["time"] + timeframe*60000) >= timeframe*60000:
        return None
    recent = bars[-11:-1]
    volbase = sum(x["volume"] for x in recent) / len(recent)
    range_ = max(current["high"] - current["low"], 1e-9)
    upper = (current["high"]-max(current["open"], current["close"])) / range_
    lower = (min(current["open"], current["close"])-current["low"]) / range_
    recent_closes = closes[-4:]
    trend = "up" if recent_closes[-1]>recent_closes[0] else "down" if recent_closes[-1]<recent_closes[0] else "flat"
    zone = "high" if rsi[-1] >= 70 else "low" if rsi[-1] <= 30 else "mid"
    stoch_zone = "high" if k[-1] >= 80 and d[-1] >= 80 else "low" if k[-1] <= 20 and d[-1] <= 20 else "mid"
    cross = ("bullish" if k[-2] <= d[-2] and k[-1] > d[-1] else
             "bearish" if k[-2] >= d[-2] and k[-1] < d[-1] else "none")
    # Timed cross evidence: latest cross can be up to three closed candles old.
    recent_cross = None
    for i in range(max(1, len(bars)-4), len(bars)):
        if k[i] is None or d[i] is None or k[i-1] is None or d[i-1] is None:
            continue
        direction = ("bullish" if k[i-1] <= d[i-1] and k[i] > d[i] else
                     "bearish" if k[i-1] >= d[i-1] and k[i] < d[i] else None)
        if direction:
            recent_cross = {"side": direction, "at": bars[i]["time"] + timeframe*60000}
    return {
        "rsi": round(rsi[-1], 2), "k": round(k[-1], 2), "d": round(d[-1], 2),
        "rsi_zone": zone, "stoch_zone": stoch_zone, "cross": cross,
        "recent_cross": recent_cross,
        "rsi_slope": "rising" if rsi[-1]>rsi[-2] else "falling" if rsi[-1]<rsi[-2] else "flat",
        "trend": trend,
        "bar": "bullish" if current["close"]>current["open"] else
               "bearish" if current["close"]<current["open"] else "doji",
        "rejection": "upper_wick" if upper >= .45 else "lower_wick" if lower >= .45 else "none",
        "rel_volume": round(current["volume"]/volbase, 2) if volbase>0 else None,
        "price": current["close"], "closed_at": current["time"] + timeframe*60000
    }


def _pattern(minutes, end_ms):
    parts = {str(tf)+"m": _state(minutes, tf, end_ms) for tf in TIMEFRAMES}
    if any(part is None for part in parts.values()):
        return None
    five = parts["5m"]
    lead = {}
    for tf in ("2m", "3m"):
        c = parts[tf]["recent_cross"]
        lead[tf] = c["side"] if c and 0 <= end_ms-c["at"] <= 10*60000 else "none"
    return {"at": end_ms, "frames": parts, "lead": lead,
            "five_minute_pattern": {
                "trend": five["trend"], "bar": five["bar"], "rejection": five["rejection"],
                "rsi_zone": five["rsi_zone"], "stoch_zone": five["stoch_zone"],
                "cross": five["cross"]}}


def _similarity(current, historic):
    """State similarity is calculated without reference to future outcomes."""
    a = current["frames"]; b = historic["frames"]
    score = 0
    for tf in ("2m","3m","5m"):
        for field in ("stoch_zone", "rsi_slope", "trend"):
            score += int(a[tf][field]==b[tf][field])
    for field in ("bar", "rejection", "rsi_zone", "cross"):
        score += int(a["5m"][field]==b["5m"][field])
    for tf in ("2m","3m"):
        score += int(current["lead"][tf]==historic["lead"][tf])
    return score


def _forward_returns(lookup, at_ms):
    """Reference entry is price at the 5m close, not a hypothetical fill."""
    entry_bar=lookup.get(at_ms-60000)
    if not entry_bar:
        return None
    result={}
    for horizon in HORIZONS:
        future=at_ms+horizon*60000
        window=[lookup.get(t) for t in range(at_ms,future,60000)]
        if len(window)!=horizon or any(x is None for x in window):
            return None
        end=window[-1]["close"]
        result[str(horizon)+"m"] = round((end/entry_bar["close"]-1)*100, 4)
    return result


def analyze_history(minutes, now_ms, max_bars=500):
    """Evaluate a recent 5m snapshot against mature prior examples (no lookahead).

    Any incomplete minute or bar is removed. Only 1m feed from ONE verified
    exchange is used; disjoint market venues are never combined.
    """
    cutoff=now_ms//60000*60000
    data=sorted({b["time"]:b for b in minutes if b["time"]+60000<=cutoff}.values(),
                key=lambda b:b["time"])
    data=data[-max_bars:]
    if not data:
        return {"status":"insufficient_history","reason":"No completed market candles"}
    lookup={b["time"]:b for b in data}
    latest_end=(data[-1]["time"]+60000)//300000*300000
    current=_pattern(data,latest_end)
    if not current:
        return {"status":"insufficient_history","reason":"Not enough aligned 2m/3m/5m oscillator history"}
    events=[]
    # Historical examples start after indicator warm-up; exclude the last 30m
    # so the 15m/30m price outcomes were actually known at comparison time.
    first=((data[0]["time"]+60000+40*300000+299999)//300000)*300000
    for anchor in range(first,latest_end-30*60000+1,300000):
        snapshot=_pattern(data,anchor)
        if not snapshot:
            continue
        outcome=_forward_returns(lookup,anchor)
        if outcome is None:
            continue
        # Never count future or the active signal candle as a historical sample.
        if anchor>=latest_end:
            continue
        events.append({"at":anchor,"snapshot":snapshot,"forward_pct":outcome,
                       "score":_similarity(current,snapshot)})
    if not events:
        return {"status":"no_mature_examples","latest":current,
                "historical_samples":0,"similar_samples":0,"analogues":[],
                "note":"Not enough mature same-venue examples for a historical comparison"}
    # Similar examples must agree on a meaningful majority of the 15
    # categorical properties; do not cherry-pick only favorable outcomes.
    matching=[e for e in events if e["score"]>=11]
    matching.sort(key=lambda e:(-e["score"],-e["at"]))
    examples=[{"at":e["at"],"similarity":e["score"],
               "forward_price_change_pct":e["forward_pct"],
               "five_minute":e["snapshot"]["five_minute_pattern"],
               "fast_lead":e["snapshot"]["lead"]}
              for e in matching[:MAX_EXAMPLES]]
    stats={}
    if matching:
        for h in ("15m","30m"):
            values=[e["forward_pct"][h] for e in matching]
            stats[h]={"examples":len(values),
                      "average_price_change_pct":round(sum(values)/len(values),4),
                      "positive":sum(v>0 for v in values),
                      "negative":sum(v<0 for v in values)}
    cross_counts=Counter((e["snapshot"]["frames"]["5m"]["cross"])
                         for e in events)
    return {"status":"ok","anchor_timeframe":"5m",
            "latest":current,"historical_samples":len(events),
            "similar_samples":len(matching),"similarity_threshold":11,
            "max_similarity":15,
            "outcomes":stats,"analogues":examples,
            "historical_5m_cross_counts":dict(cross_counts),
            "note":"Non-executable price changes, not profits. Small overlapping samples; no independent backtest."}
