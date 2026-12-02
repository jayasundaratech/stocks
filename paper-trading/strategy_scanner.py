"""OHLCV evidence scanner for registered XAUTUSDT paper-scalping hypotheses.

Every 2m evaluation records a result for all 100 strategy IDs. Only strategies
with actually available verified data can emit candidates; never synthesize
footprint, order-book, futures funding, or news-release surprises from candles.
All indicators use completed candles only. Trading is managed elsewhere.
"""
import datetime as dt
import math
import statistics
from zoneinfo import ZoneInfo

from strategy_catalog import CATALOG, coverage_summary

MIN_CANDLES = 45
MAX_CANDIDATES = 100

def _ema(values, period):
    if not values or period < 2:
        return []
    out = [float(values[0])]
    alpha = 2 / (period + 1)
    for x in values[1:]:
        out.append(alpha * float(x) + (1-alpha) * out[-1])
    return out

def _rsi(values, period):
    if len(values) <= period:
        return []
    diffs = [float(b)-float(a) for a,b in zip(values, values[1:])]
    ups = [max(d, 0) for d in diffs[:period]]
    downs = [-min(d, 0) for d in diffs[:period]]
    up,down = sum(ups)/period,sum(downs)/period
    out=[50.0]*(period)
    for i,d in enumerate(diffs[period-1:],start=period):
        if i>period:
            up=(up*(period-1)+max(d,0))/period
            down=(down*(period-1)+max(-d,0))/period
        out.append(100.0 if down==0 and up>0 else 50.0 if down==0 else 100-100/(1+up/down))
    return out

def _atr(bars, period=14):
    tr=[max(b["high"]-b["low"], abs(b["high"]-a["close"]),
            abs(b["low"]-a["close"])) for a,b in zip(bars[-period-1:-1],bars[-period:])]
    return sum(tr)/len(tr) if tr else 0.0

def _stoch(bars, period):
    out=[]
    for i in range(len(bars)):
        sample=bars[max(0,i-period+1):i+1]
        hi=max(b["high"] for b in sample)
        lo=min(b["low"] for b in sample)
        out.append(50.0 if hi==lo else 100*(bars[i]["close"]-lo)/(hi-lo))
    return out

def _vwap(bars):
    day=bars[-1]["time"]//86400000
    selected=[b for b in bars if b["time"]//86400000==day]
    volume=sum(b["volume"] for b in selected)
    return (sum((b["high"]+b["low"]+b["close"])/3*b["volume"] for b in selected)/volume
            if volume>0 else None)

def _sar(bars, step=.02, maximum=.2):
    if len(bars)<4:
        return None
    bullish=bars[1]["close"]>=bars[0]["close"]
    point=bars[0]["low"] if bullish else bars[0]["high"]
    extreme=bars[0]["high"] if bullish else bars[0]["low"]
    acceleration=step
    for i in range(1,len(bars)):
        forecast=point+acceleration*(extreme-point)
        if bullish:
            point=min(forecast,bars[i-1]["low"],bars[i-2]["low"] if i>1 else bars[i-1]["low"])
            if bars[i]["low"]<point:
                bullish=False;point=extreme;extreme=bars[i]["low"];acceleration=step
            elif bars[i]["high"]>extreme:
                extreme=bars[i]["high"];acceleration=min(maximum,acceleration+step)
        else:
            point=max(forecast,bars[i-1]["high"],bars[i-2]["high"] if i>1 else bars[i-1]["high"])
            if bars[i]["high"]>point:
                bullish=True;point=extreme;extreme=bars[i]["high"];acceleration=step
            elif bars[i]["low"]<extreme:
                extreme=bars[i]["low"];acceleration=min(maximum,acceleration+step)
    return "BUY" if bullish else "SELL",point

def _confirmed_swings(bars, side, lookback=24):
    """2-bars-right confirmed pivots; today's signal is never a pivot."""
    found=[]
    low=side=="BUY"
    limit=len(bars)-3
    for i in range(max(2,len(bars)-lookback),limit):
        x=bars[i]["low"] if low else bars[i]["high"]
        near=bars[i-2:i]+bars[i+1:i+3]
        if (all(x<=b["low"] for b in near) if low else
                all(x>=b["high"] for b in near)):
            found.append(i)
    return found[-2:]

def _session_bounds(bars, zone, hour, minute, opening=16):
    local=dt.datetime.fromtimestamp(bars[-1]["time"]/1000,dt.timezone.utc).astimezone(ZoneInfo(zone))
    start=local.replace(hour=hour,minute=minute,second=0,microsecond=0)
    elapsed=(local-start).total_seconds()/60
    if elapsed<opening or elapsed>240:
        return None
    window=[b for b in bars if 0 <= (dt.datetime.fromtimestamp(
        b["time"]/1000,dt.timezone.utc).astimezone(ZoneInfo(zone))-start).total_seconds()/60 < opening]
    if len(window)<opening//2:
        return None
    return max(x["high"] for x in window),min(x["low"] for x in window)

def _cross(previous,current,level,up=True):
    return previous<=level<current if up else previous>=level>current

def _signal(spec,bars):
    """Return (side, level, evidence), or None; no fills, weights or prediction."""
    c=[b["close"] for b in bars]
    p,before=c[-1],c[-2]
    cur,prev=bars[-1],bars[-2]
    rule=spec.rule
    prm=spec.params
    look=int(prm.get("lookback",14))
    fast=int(prm.get("fast",9))
    slow=int(prm.get("slow",21))
    band=float(prm.get("band",2.0))
    threshold=float(prm.get("threshold",30))
    high=max(b["high"] for b in bars[-look-1:-1])
    low=min(b["low"] for b in bars[-look-1:-1])
    hi20=max(b["high"] for b in bars[-21:-1])
    lo20=min(b["low"] for b in bars[-21:-1])
    direction="BUY" if p>before else "SELL" if p<before else None
    if not direction:
        return None
    efast=_ema(c,fast)
    eslow=_ema(c,slow)
    atr=_atr(bars)
    if atr<=0:
        return None
    vol_avg=sum(b["volume"] for b in bars[-11:-1])/10
    relvol=cur["volume"]/vol_avg if vol_avg>0 else 0
    width=max(1e-8,cur["high"]-cur["low"])
    body=abs(cur["close"]-cur["open"])/width
    vwap=_vwap(bars)
    rsi=_rsi(c,int(prm.get("rsi_period",9)))
    stochastic=_stoch(bars,look)
    evidence=None
    side=None
    level=p

    if rule=="ema_cross":
        if _cross(efast[-2]-eslow[-2],efast[-1]-eslow[-1],0,True) and direction=="BUY":
            side="BUY";level=efast[-1]
        elif _cross(efast[-2]-eslow[-2],efast[-1]-eslow[-1],0,False) and direction=="SELL":
            side="SELL";level=efast[-1]
    elif rule=="ema_pullback":
        if efast[-1]>eslow[-1] and cur["low"]<=efast[-1] and direction=="BUY" and p>efast[-1]:
            side="BUY";level=efast[-1]
        elif efast[-1]<eslow[-1] and cur["high"]>=efast[-1] and direction=="SELL" and p<efast[-1]:
            side="SELL";level=efast[-1]
    elif rule=="vwap_trend" and vwap:
        if eslow[-1]<efast[-1] and before<=vwap<p and direction=="BUY":side="BUY";level=vwap
        elif eslow[-1]>efast[-1] and before>=vwap>p and direction=="SELL":side="SELL";level=vwap
    elif rule=="structure":
        left,right=bars[-8:-5],bars[-5:-2]
        if max(x["high"] for x in right)>max(x["high"] for x in left) and min(x["low"] for x in right)>min(x["low"] for x in left) and direction=="BUY":
            side="BUY";level=high
        elif max(x["high"] for x in right)<max(x["high"] for x in left) and min(x["low"] for x in right)<min(x["low"] for x in left) and direction=="SELL":
            side="SELL";level=low
    elif rule=="macd_cross":
        difference=[a-b for a,b in zip(efast,eslow)]
        signal=_ema(difference,9)
        if _cross(difference[-2]-signal[-2],difference[-1]-signal[-1],0,True) and direction=="BUY":side="BUY"
        elif _cross(difference[-2]-signal[-2],difference[-1]-signal[-1],0,False) and direction=="SELL":side="SELL"
    elif rule=="psar":
        now=_sar(bars);old=_sar(bars[:-1])
        if now and old and now[0]!=old[0] and now[0]==direction:
            side=direction;level=now[1]
    elif rule=="range_break":
        minimum=float(prm.get("volume_min",0.65))
        if relvol>=minimum and p>high and before<=high and direction=="BUY":side="BUY";level=high
        elif relvol>=minimum and p<low and before>=low and direction=="SELL":side="SELL";level=low
    elif rule=="bb_squeeze":
        def width_of(samples):
            avg=statistics.mean(samples)
            std=statistics.pstdev(samples)
            return std/max(abs(avg),1e-9)
        narrow=width_of(c[-look-1:-1])<statistics.median(
            [width_of(c[i-look:i]) for i in range(max(look,len(c)-look-18),len(c)-1)])
        if narrow and relvol>=0.85 and body>=.4:
            if p>high and direction=="BUY":side="BUY";level=high
            elif p<low and direction=="SELL":side="SELL";level=low
    elif rule=="inside":
        mother,inner=bars[-3],bars[-2]
        if inner["high"]<mother["high"] and inner["low"]>mother["low"]:
            if p>mother["high"] and direction=="BUY":side="BUY";level=mother["high"]
            elif p<mother["low"] and direction=="SELL":side="SELL";level=mother["low"]
    elif rule=="flag":
        trend_start=c[-11]
        compress=bars[-5:-1]
        if max(b["high"] for b in compress)-min(b["low"] for b in compress)<atr*2.5:
            if p>max(b["high"] for b in compress) and direction=="BUY" and before>trend_start+atr:side="BUY"
            elif p<min(b["low"] for b in compress) and direction=="SELL" and before<trend_start-atr:side="SELL"
    elif rule=="retest":
        edge_high=max(b["high"] for b in bars[-look-2:-2])
        edge_low=min(b["low"] for b in bars[-look-2:-2])
        tolerance=float(prm.get("tolerance_atr",.25))*atr
        if prev["close"]>edge_high and cur["low"]<=edge_high+tolerance and p>edge_high and direction=="BUY":
            side="BUY";level=edge_high
        elif prev["close"]<edge_low and cur["high"]>=edge_low-tolerance and p<edge_low and direction=="SELL":
            side="SELL";level=edge_low
    elif rule in ("range_bounce","pivot_bounce"):
        if rule=="pivot_bounce":
            day=cur["time"]//86400000
            prior=[b for b in bars if b["time"]//86400000==day-1]
            if not prior:return None
            middle=(max(x["high"] for x in prior)+min(x["low"] for x in prior)+prior[-1]["close"])/3
            high=low=middle
        if cur["low"]<=low+.18*atr and direction=="BUY" and (cur["close"]-cur["low"])/width>=.65:
            side="BUY";level=low
        elif cur["high"]>=high-.18*atr and direction=="SELL" and (cur["high"]-cur["close"])/width>=.65:
            side="SELL";level=high
    elif rule=="vwap_fade" and vwap:
        if before<vwap-.65*atr and p>before and direction=="BUY" and cur["low"]<before:side="BUY";level=vwap
        elif before>vwap+.65*atr and p<before and direction=="SELL" and cur["high"]>before:side="SELL";level=vwap
    elif rule in ("bb_fade","keltner"):
        avg=statistics.mean(c[-look-1:-1])
        dist=(band*statistics.pstdev(c[-look-1:-1]) if rule=="bb_fade" else band*atr)
        upper,lower=avg+dist,avg-dist
        if rule=="bb_fade":
            if prev["low"]<lower and p>before and direction=="BUY" and cur["close"]>cur["open"]:side="BUY";level=lower
            elif prev["high"]>upper and p<before and direction=="SELL" and cur["close"]<cur["open"]:side="SELL";level=upper
        else:
            if before<=upper<p and direction=="BUY" and relvol>=.9:side="BUY";level=upper
            elif before>=lower>p and direction=="SELL" and relvol>=.9:side="SELL";level=lower
    elif rule=="rsi_turn" and len(rsi)>2:
        cut=float(prm.get("threshold",30))
        if rsi[-2]<cut<=rsi[-1] and direction=="BUY":side="BUY"
        elif rsi[-2]>100-cut>=rsi[-1] and direction=="SELL":side="SELL"
    elif rule=="stoch_turn":
        cut=threshold if "threshold" in prm else 20
        if stochastic[-2]<cut<=stochastic[-1] and direction=="BUY":side="BUY"
        elif stochastic[-2]>100-cut>=stochastic[-1] and direction=="SELL":side="SELL"
    elif rule in ("rsi_div","stoch_div"):
        lows=_confirmed_swings(bars,"BUY")
        highs=_confirmed_swings(bars,"SELL")
        indicator=_rsi(c,9) if rule=="rsi_div" else _stoch(bars,14)
        if len(lows)==2 and bars[lows[-1]]["low"]<bars[lows[-2]]["low"] and indicator[lows[-1]]>indicator[lows[-2]] and direction=="BUY":
            side="BUY";level=bars[lows[-1]]["low"]
        elif len(highs)==2 and bars[highs[-1]]["high"]>bars[highs[-2]]["high"] and indicator[highs[-1]]<indicator[highs[-2]] and direction=="SELL":
            side="SELL";level=bars[highs[-1]]["high"]
    elif rule in ("failed_break","sweep"):
        if cur["low"]<lo20 and p>lo20 and direction=="BUY" and (p-cur["low"])/width>.6:side="BUY";level=lo20
        elif cur["high"]>hi20 and p<hi20 and direction=="SELL" and (cur["high"]-p)/width>.6:side="SELL";level=hi20
    elif rule=="exhaustion":
        vol_min=float(prm.get("volume_min",1.3))
        if relvol>=vol_min and cur["low"]<=low and direction=="BUY" and (min(p,cur["open"])-cur["low"])/width>=.3:side="BUY";level=low
        elif relvol>=vol_min and cur["high"]>=high and direction=="SELL" and (cur["high"]-max(p,cur["open"]))/width>=.3:side="SELL";level=high
    elif rule=="double":
        lows=_confirmed_swings(bars,"BUY")
        highs=_confirmed_swings(bars,"SELL")
        if len(lows)==2 and abs(bars[lows[0]]["low"]-bars[lows[1]]["low"])<atr*.4 and direction=="BUY" and p>before:
            side="BUY";level=bars[lows[-1]]["low"]
        elif len(highs)==2 and abs(bars[highs[0]]["high"]-bars[highs[1]]["high"])<atr*.4 and direction=="SELL" and p<before:
            side="SELL";level=bars[highs[-1]]["high"]
    elif rule in ("session_orb","london_orb","newyork_orb"):
        zone,hour,minute=("Europe/London",8,0) if rule=="london_orb" else (
            ("America/New_York",9,30) if rule=="newyork_orb" else ("UTC",0,0))
        session=_session_bounds(bars,zone,hour,minute)
        if session:
            upper,lower=session
            if before<=upper<p and direction=="BUY":side="BUY";level=upper
            elif before>=lower>p and direction=="SELL":side="SELL";level=lower
    elif rule=="asia_sweep":
        local=dt.datetime.fromtimestamp(cur["time"]/1000,dt.timezone.utc)
        recent=[b for b in bars if b["time"]//86400000==cur["time"]//86400000 and
                dt.datetime.fromtimestamp(b["time"]/1000,dt.timezone.utc).hour<6]
        if local.hour>=6 and len(recent)>=60:
            upper=max(b["high"] for b in recent)
            lower=min(b["low"] for b in recent)
            if cur["low"]<lower and p>lower and direction=="BUY":side="BUY";level=lower
            elif cur["high"]>upper and p<upper and direction=="SELL":side="SELL";level=upper
    elif rule=="cci_turn":
        typical=[(x["high"]+x["low"]+x["close"])/3 for x in bars[-look-2:]]
        def cci(sequence):
            subset=sequence[-look:]
            avg=statistics.mean(subset)
            mean_dev=statistics.mean(abs(x-avg) for x in subset)
            return (subset[-1]-avg)/(.015*mean_dev) if mean_dev>0 else 0.0
        prev_cci=cci(typical[:-1]);now_cci=cci(typical)
        if prev_cci<-threshold<=now_cci and direction=="BUY":side="BUY"
        elif prev_cci>threshold>=now_cci and direction=="SELL":side="SELL"
    elif rule=="williams_turn":
        cut=float(prm.get("threshold",20))
        def will(b):
            h=max(x["high"] for x in b[-look:])
            lo=min(x["low"] for x in b[-look:])
            return -50 if h==lo else -100*(h-b[-1]["close"])/(h-lo)
        previous,now=will(bars[:-1]),will(bars)
        if previous<-100+cut<=now and direction=="BUY":side="BUY"
        elif previous>-cut>=now and direction=="SELL":side="SELL"
    elif rule=="micro_momentum":
        # Deliberately frequent experimental entry: follow the actual latest
        # completed directional candle, optionally requiring 2/3/4 same-side
        # bars. No fabricated volatility, volume or promised profitability.
        sample=bars[-max(1,look):]
        aligned=all(x["close"]>x["open"] for x in sample) if direction=="BUY" else all(
            x["close"]<x["open"] for x in sample)
        if (aligned and body>=float(prm.get("min_body",0.10)) and relvol>0):
            side=direction
            level=before
    elif rule=="obv_confirm":
        delta=[(x["volume"] if x["close"]>y["close"] else
                -x["volume"] if x["close"]<y["close"] else 0)
               for y,x in zip(bars[:-1],bars[1:])]
        window=delta[-look:]
        if relvol>=float(prm.get("volume_min",0.8)):
            if sum(window)>0 and p>high and direction=="BUY":side="BUY";level=high
            elif sum(window)<0 and p<low and direction=="SELL":side="SELL";level=low
    if side is None:return None
    if side!=direction:return None
    # Favor stronger closed-candle displacement and participation; not a
    # predicted probability or optimized ranking of expected returns.
    score=round(min(1.0, .30+.38*body+.14*min(2,relvol)/2+.18*min(1,abs(p-before)/atr)),4)
    return side,round(float(level),6),score

def scan_strategies(bars, extra_data=None):
    """Evaluate all specs; emit supported signals and 100 auditable statuses."""
    ready=coverage_summary(extra_data)
    if len(bars)<MIN_CANDLES:
        return {"coverage":ready,"candidates":[],"evaluations":[
            {"strategy_id":s.id,"status":"INSUFFICIENT_CLOSED_HISTORY"}
            for s in CATALOG],"signal_count":0}
    times=[x.get("time") for x in bars]
    if not all(isinstance(t,(int,float)) and math.isfinite(t) for t in times) or any(a>=b for a,b in zip(times,times[1:])):
        raise ValueError("Invalid/nonchronological candle timestamps")
    mark=float(bars[-1]["close"])
    if not math.isfinite(mark) or mark<=0 or any(
        not all(isinstance(b.get(k),(float,int)) and math.isfinite(b[k])
                for k in ("high","low","open","close","volume")) for b in bars[-80:]):
        raise ValueError("Invalid price/volume observations")
    available={"ohlcv"}|set(extra_data or ())
    candidates=[];results=[]
    prior=bars[-11:-1]
    avg=sum(x["volume"] for x in prior)/len(prior)
    relvol=bars[-1]["volume"]/avg if avg>0 else 0.0
    for s in CATALOG:
        if s.required_data not in available:
            results.append({"strategy_id":s.id,"status":"DATA_UNAVAILABLE","requires":s.required_data})
            continue
        if s.required_data!="ohlcv":
            # The existing engine does not parse or validate specialized raw
            # feeds, so do not let an availability flag invent execution data.
            results.append({"strategy_id":s.id,"status":"ADAPTER_NOT_IMPLEMENTED","requires":s.required_data})
            continue
        try:
            decision=_signal(s,bars)
        except (ArithmeticError,TypeError,ValueError,statistics.StatisticsError):
            results.append({"strategy_id":s.id,"status":"INVALID_INDICATOR_INPUT"})
            continue
        if not decision:
            results.append({"strategy_id":s.id,"status":"NO_SIGNAL"})
            continue
        side,level,score=decision
        invalid=(min(x["low"] for x in bars[-7:]) if side=="BUY"
                 else max(x["high"] for x in bars[-7:]))
        if not (invalid<mark if side=="BUY" else invalid>mark):
            results.append({"strategy_id":s.id,"status":"INVALID_STOP_GEOMETRY"})
            continue
        candidate={
            "strategy_id":s.id,"strategy_name":s.name,
            "strategy_family":s.family,"pattern":"catalog_"+s.rule,
            "side":side,"time":bars[-1]["time"],"price":round(mark,6),
            "reference_level":level,"invalidation_level":round(invalid,6),
            "relative_volume":round(relvol,3),"score":score,
            "status":"EXPERIMENTAL_UNVALIDATED",
            "evidence":"Closed OHLCV rule: "+s.rule+"; parameter set "+str(dict(s.params))[:90],
        }
        candidates.append(candidate)
        results.append({"strategy_id":s.id,"status":"SIGNAL","side":side,"score":score})
    # Screening all 100 does not imply all 100 simultaneously get positions;
    # the available portfolio slots/risk engine enforce their own constraints.
    candidates.sort(key=lambda x:(-x["score"],x["strategy_id"]))
    return {"coverage":ready,"candidates":candidates[:MAX_CANDIDATES],
            "signal_count":len(candidates),"evaluations":results,
            "executable_candidates":len(candidates[:MAX_CANDIDATES]),
            "method":"As-of closed 2m OHLCV; unvalidated experimental variant scans"}
