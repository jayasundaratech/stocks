"""Closed-candle multi-timeframe RSI/Stochastic RSI review for XAUT paper agents.

RSI: Wilder RMA(14). Stoch RSI: (14 RSI, 14 stochastic, SMA3 K, SMA3 D).
Divergences are confirmed with non-overlapping price/RSI pivot highs and lows;
signals are hypotheses, not automatic executions or guaranteed reversals.
"""
import math

FRAMES=(2,3,5,15,30)
MIN_BARS=35


def aggregate_closed(minutes, timeframe, now_ms):
    """Full, gap-free minute groups only; reject incomplete active candles."""
    ms=timeframe*60000
    groups={}
    for bar in sorted(minutes,key=lambda x:x["time"]):
        t=bar["time"]//ms*ms
        if t+ms>now_ms//60000*60000:
            continue
        groups.setdefault(t,[]).append(bar)
    out=[]
    for t,rows in sorted(groups.items()):
        if len(rows)!=timeframe:
            continue
        if any(rows[i]["time"]!=t+i*60000 for i in range(timeframe)):
            continue
        out.append({"time":t,"open":rows[0]["open"],"high":max(x["high"] for x in rows),
                    "low":min(x["low"] for x in rows),"close":rows[-1]["close"],
                    "volume":sum(x["volume"] for x in rows)})
    return out


def rsi_series(closes,period=14):
    out=[None]*len(closes)
    if len(closes)<=period:
        return out
    changes=[closes[i]-closes[i-1] for i in range(1,len(closes))]
    gain=sum(max(0,x) for x in changes[:period])/period
    loss=sum(max(0,-x) for x in changes[:period])/period
    def calculate(g,l):
        return 50.0 if g==0 and l==0 else 100.0 if l==0 else 100-100/(1+g/l)
    out[period]=calculate(gain,loss)
    for i in range(period+1,len(closes)):
        change=changes[i-1]
        gain=(gain*(period-1)+max(0,change))/period
        loss=(loss*(period-1)+max(0,-change))/period
        out[i]=calculate(gain,loss)
    return out


def stoch_rsi_series(rsi,period=14,smooth_k=3,smooth_d=3):
    raw=[None]*len(rsi)
    k=[None]*len(rsi)
    d=[None]*len(rsi)
    for i in range(len(rsi)):
        window=rsi[i-period+1:i+1]
        if len(window)!=period or any(x is None for x in window):
            continue
        lo=min(window);hi=max(window)
        # Undefined on a flat RSI window: no false oscillator signal.
        if hi>lo:
            raw[i]=100*(rsi[i]-lo)/(hi-lo)
        w=raw[i-smooth_k+1:i+1]
        if len(w)==smooth_k and all(x is not None for x in w):
            k[i]=sum(w)/smooth_k
        v=k[i-smooth_d+1:i+1]
        if len(v)==smooth_d and all(x is not None for x in v):
            d[i]=sum(v)/smooth_d
    return k,d


def confirmed_pivots(values,side,wing=2):
    """Pivot at i only if both left and right closed bars confirm it."""
    pivots=[]
    for i in range(wing,len(values)-wing):
        segment=values[i-wing:i+wing+1]
        if any(x is None for x in segment):
            continue
        center=values[i]
        if side=="high" and center==max(segment) and segment.count(center)==1:
            pivots.append(i)
        elif side=="low" and center==min(segment) and segment.count(center)==1:
            pivots.append(i)
    return pivots


def divergences(bars,rsi,lookback=24,oscillator_name="rsi"):
    """Price pivot at i vs RSI at the SAME i (not cherry-picked RSI pivots)."""
    if len(bars)<10:
        return []
    end=len(bars)
    result=[]
    for side in ("high","low"):
        prices=[b[side] for b in bars]
        ps=[i for i in confirmed_pivots(prices,side) if i>=end-lookback and rsi[i] is not None]
        if len(ps)<2:
            continue
        a,b=ps[-2:]
        if side=="high" and prices[b]>prices[a] and rsi[b]<rsi[a]:
            result.append({"type":"bearish_"+oscillator_name+"_divergence","pivot_times":[bars[a]["time"],bars[b]["time"]],
                           "price_a":round(prices[a],4),"price_b":round(prices[b],4),
                           "rsi_a":round(rsi[a],2),"rsi_b":round(rsi[b],2)})
        if side=="low" and prices[b]<prices[a] and rsi[b]>rsi[a]:
            result.append({"type":"bullish_"+oscillator_name+"_divergence","pivot_times":[bars[a]["time"],bars[b]["time"]],
                           "price_a":round(prices[a],4),"price_b":round(prices[b],4),
                           "rsi_a":round(rsi[a],2),"rsi_b":round(rsi[b],2)})
    return result


def analyze_frame(bars,timeframe,now_ms,source):
    ms=timeframe*60000
    # All observed source bars MUST be fully closed and recent.
    rows=sorted((x for x in bars if x["time"]+ms<=now_ms//60000*60000),
                key=lambda x:x["time"])
    rows=list({x["time"]:x for x in rows}.values())
    if len(rows)<MIN_BARS:
        return {"timeframe":str(timeframe)+"m","status":"insufficient_history",
                "candles":len(rows),"required":MIN_BARS,"source":source}
    if any(b["time"]-a["time"]!=ms for a,b in zip(rows[-MIN_BARS:],rows[-MIN_BARS+1:])):
        return {"timeframe":str(timeframe)+"m","status":"candle_gaps","source":source}
    # Latest closed candle should be no more than 1 period + 4 minutes old.
    if now_ms-(rows[-1]["time"]+ms)>ms+240000:
        return {"timeframe":str(timeframe)+"m","status":"stale","source":source}
    closes=[x["close"] for x in rows]
    rs=rsi_series(closes)
    ks,ds=stoch_rsi_series(rs)
    if any(x is None for x in (rs[-1],rs[-2],ks[-1],ks[-2],ds[-1],ds[-2])):
        return {"timeframe":str(timeframe)+"m","status":"indicator_warmup",
                "candles":len(rows),"source":source}
    r,prev_r=rs[-1],rs[-2]
    k,prev_k=ks[-1],ks[-2]
    d,prev_d=ds[-1],ds[-2]
    signals=[]
    if r>=70: signals.append("rsi_overbought")
    if r<=30: signals.append("rsi_oversold")
    if k>=80 and d>=80: signals.append("stoch_rsi_overbought")
    if k<=20 and d<=20: signals.append("stoch_rsi_oversold")
    if prev_k<=prev_d and k>d:
        signals.append("stoch_bullish_cross")
        if min(prev_k,prev_d)<=20:signals.append("stoch_bullish_cross_near_oversold")
    if prev_k>=prev_d and k<d:
        signals.append("stoch_bearish_cross")
        if max(prev_k,prev_d)>=80:signals.append("stoch_bearish_cross_near_overbought")
    if r<prev_r and closes[-1]>closes[-2]:signals.append("rsi_momentum_nonconfirmation")
    if r>prev_r and closes[-1]<closes[-2]:signals.append("rsi_recovery_nonconfirmation")
    div=divergences(rows,rs)+divergences(rows,ks,oscillator_name="stoch_rsi")
    signals.extend(x["type"] for x in div)
    return {"timeframe":str(timeframe)+"m","status":"ok","source":source,
            "last_closed_candle":rows[-1]["time"],"candles":len(rows),
            "rsi14":round(r,2),"rsi_previous":round(prev_r,2),
            "stoch_k":round(k,2),"stoch_d":round(d,2),
            "stoch_k_previous":round(prev_k,2),"stoch_d_previous":round(prev_d,2),
            "signals":signals,"divergences":div}


def analyze_multi_timeframe(minutes,source,now_ms,native_frames=None):
    native_frames=native_frames or {}
    result={}
    for tf in FRAMES:
        if tf in native_frames:
            bars=native_frames[tf]
            provider=source+" (native "+str(tf)+"m)"
        else:
            bars=aggregate_closed(minutes,tf,now_ms)
            provider=source+" (aggregated 1m)"
        result[str(tf)+"m"]=analyze_frame(bars,tf,now_ms,provider)
    return result
