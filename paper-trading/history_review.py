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
    return _features(aggregate_closed(minutes, timeframe, end_ms), timeframe, end_ms)


def _features(bars, timeframe, end_ms):
    """Use only fully closed candles available at the historical anchor."""
    bars=[x for x in bars if x["time"]+timeframe*60000<=end_ms]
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


def _pattern(minutes, end_ms, native_frames=None):
    parts = {str(tf)+"m": _state(minutes, tf, end_ms) for tf in TIMEFRAMES}
    if any(part is None for part in parts.values()):
        return None
    five = parts["5m"]
    lead = {}
    for tf in ("2m", "3m"):
        c = parts[tf]["recent_cross"]
        lead[tf] = c["side"] if c and 0 <= end_ms-c["at"] <= 10*60000 else "none"
    # Higher-timeframe context is retrieved AS OF the historical event, never
    # with indicator values calculated using future native 15m/30m candles.
    higher={}
    for tf in (15,30):
        observed = _features((native_frames or {}).get(tf,[]),tf,end_ms)
        higher[str(tf)+"m"] = ({
            "rsi": observed["rsi"], "stoch_zone": observed["stoch_zone"],
            "trend": observed["trend"], "cross": observed["cross"]}
            if observed else {"status":"unavailable"})
    return {"at": end_ms, "frames": parts, "lead": lead,
            "higher": higher,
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


def _archive_record(event, source):
    snap=event["snapshot"]
    return {"at":event["at"],"source":source,
            "frames":{tf:{field:snap["frames"][tf][field]
                          for field in ("stoch_zone","rsi_slope","trend")}
                      for tf in ("2m","3m","5m")},
            "five":{key:snap["frames"]["5m"][key]
                    for key in ("bar","rejection","rsi_zone","cross")},
            "lead":snap["lead"],"higher":snap["higher"],
            "forward_pct":event["forward_pct"]}


def _similarity_archived(current, archived):
    a=current["frames"]; b=archived["frames"]
    score=sum(int(a[tf][key]==b[tf][key])
              for tf in ("2m","3m","5m")
              for key in ("stoch_zone","rsi_slope","trend"))
    score+=sum(int(a["5m"][key]==archived["five"][key])
               for key in ("bar","rejection","rsi_zone","cross"))
    score+=sum(int(current["lead"][tf]==archived["lead"][tf])
               for tf in ("2m","3m"))
    return score


def analyze_history(minutes, now_ms, source="unknown", archive=None,
                    native_frames=None, max_bars=500):
    """Compare current setup with past *mature* cases, archive <=300.

    Learning here means storing verified price observations and their later
    returns, not training model weights. All features are causal as-of a bar.
    """
    cutoff=now_ms//60000*60000
    data=sorted({b["time"]:b for b in minutes if b["time"]+60000<=cutoff}.values(),
                key=lambda b:b["time"])[-max_bars:]
    if not data:
        return {"status":"insufficient_history","reason":"No completed market candles",
                "archive":[]}
    lookup={b["time"]:b for b in data}
    latest_end=(data[-1]["time"]+60000)//300000*300000
    current=_pattern(data,latest_end,native_frames)
    safe_archive=[]
    for row in (archive or [])[-300:]:
        if row.get("source")==source and row.get("at",0)<latest_end-30*60000:
            safe_archive.append(row)
    if not current:
        return {"status":"insufficient_history",
                "reason":"Not enough aligned 2m/3m/5m oscillator history",
                "archive":safe_archive}
    events=[]
    # All indicators warm up using only candles at or before each anchor.
    first=((data[0]["time"]+60000+40*300000+299999)//300000)*300000
    for anchor in range(first,latest_end-30*60000+1,300000):
        snap=_pattern(data,anchor,native_frames)
        if not snap:
            continue
        forward=_forward_returns(lookup,anchor)
        if forward is not None and anchor<latest_end:
            events.append({"at":anchor,"snapshot":snap,"forward_pct":forward})
    seen={row["at"] for row in safe_archive}
    for event in events:
        if event["at"] not in seen:
            safe_archive.append(_archive_record(event,source))
            seen.add(event["at"])
    safe_archive=sorted(safe_archive,key=lambda x:x["at"])[-300:]
    matching=[]
    for sample in safe_archive:
        score=_similarity_archived(current,sample)
        if score>=11:
            matching.append((score,sample))
    matching.sort(key=lambda z:(-z[0],-z[1]["at"]))
    examples=[{"at":s["at"],"similarity":score,
               "forward_price_change_pct":s["forward_pct"],
               "five_minute":s["five"],"fast_lead":s["lead"],
               "historical_higher_timeframes":s["higher"]}
              for score,s in matching[:MAX_EXAMPLES]]
    outcomes={}
    for timeframe in ("15m","30m"):
        if matching:
            vals=[x["forward_pct"][timeframe] for _,x in matching]
            outcomes[timeframe]={"examples":len(vals),
                                "average_price_change_pct":round(sum(vals)/len(vals),4),
                                "positive":sum(v>0 for v in vals),
                                "negative":sum(v<0 for v in vals)}
    counts=Counter(row["five"]["cross"] for row in safe_archive)
    return {
        "status":"ok" if safe_archive else "no_mature_examples",
        "anchor_timeframe":"5m","latest":current,
        "historical_samples":len(safe_archive),
        "similar_samples":len(matching),
        "similarity_threshold":11,"max_similarity":15,
        "outcomes":outcomes,"analogues":examples,
        "historical_5m_cross_counts":dict(counts),
        "archive":safe_archive,
        "note":"Causal observational price changes, not executed/backtested profits. "
               "Overlapping cases and small samples may be misleading."
    }
