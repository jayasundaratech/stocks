"""Independent price-action XAUTUSDT paper simulator. No indicators, no exchange orders.
Uses only completed same-venue 1m bars to construct 2m, 15m and 1h candles.
Existing VWAP/EMA strategy and its account are NOT modified.
"""
import datetime as dt
import math

ID="GOLD_STRUCTURE_SCALP"
FEE=.0004
SLIPPAGE=.0002
RISK=.01
LEVERAGE=5.
BASE=1000.
DAY_LIMIT=.03

def aggregate(minutes, span):
    ms=span*60000
    groups={}
    for bar in minutes:
        key=bar["time"]//ms*ms
        groups.setdefault(key,[]).append(bar)
    result=[]
    for key,rows in sorted(groups.items()):
        rows=sorted(rows,key=lambda x:x["time"])
        if len(rows)!=span or any(r["time"]!=key+i*60000 for i,r in enumerate(rows)):
            continue
        result.append({"time":key,"open":rows[0]["open"],"close":rows[-1]["close"],
                       "high":max(r["high"] for r in rows),"low":min(r["low"] for r in rows)})
    return result

def pivots(bars, width=2):
    highs=[];lows=[]
    for i in range(width,len(bars)-width):
        b=bars[i];around=bars[i-width:i]+bars[i+1:i+width+1]
        if b["high"]>max(x["high"] for x in around):highs.append((i,b["high"]))
        if b["low"]<min(x["low"] for x in around):lows.append((i,b["low"]))
    return highs,lows

def trend(bars):
    if len(bars)<12:return "unknown"
    hi,lo=pivots(bars)
    if len(hi)<2 or len(lo)<2:return "unknown"
    higher=hi[-1][1]>hi[-2][1] and lo[-1][1]>lo[-2][1]
    lower=hi[-1][1]<hi[-2][1] and lo[-1][1]<lo[-2][1]
    if higher:return "bullish"
    if lower:return "bearish"
    # A completed structural break can signal a new direction.
    if bars[-1]["close"]>hi[-1][1] and lo[-1][1]>=lo[-2][1]:return "bullish"
    if bars[-1]["close"]<lo[-1][1] and hi[-1][1]<=hi[-2][1]:return "bearish"
    return "mixed"

def zone(bars,side):
    """Latest confirmed 15m base followed by unusually strong displacement."""
    if len(bars)<15:return None
    average=sum(x["high"]-x["low"] for x in bars[-15:-1])/14
    for i in range(len(bars)-2,max(1,len(bars)-30),-1):
        base=bars[i-1];move=bars[i]
        displacement=abs(move["close"]-move["open"])>=max(average*1.1,move["close"]*.0001)
        if not displacement:continue
        if side=="BUY" and base["close"]<=base["open"] and move["close"]>move["open"] and move["close"]>base["high"]:
            return {"low":base["low"],"high":max(base["open"],base["close"]),"time":base["time"]}
        if side=="SELL" and base["close"]>=base["open"] and move["close"]<move["open"] and move["close"]<base["low"]:
            return {"low":min(base["open"],base["close"]),"high":base["high"],"time":base["time"]}
    return None

def scan(minutes,style="aggressive"):
    h1=aggregate(minutes,60);m15=aggregate(minutes,15);m2=aggregate(minutes,2)
    info={"strategy_id":ID,"status":"NO_SIGNAL","reason":"insufficient_closed_candles",
          "h1_trend":trend(h1),"m15_trend":trend(m15),"entry_style":style}
    if len(h1)<12 or len(m15)<15 or len(m2)<18:return info
    if info["h1_trend"]!=info["m15_trend"] or info["h1_trend"] not in ("bullish","bearish"):
        info["reason"]="h1_m15_not_aligned";return info
    side="BUY" if info["h1_trend"]=="bullish" else "SELL"
    area=zone(m15,side)
    if not area:
        info["reason"]="no_confirmed_15m_zone";return info
    info["zone"]=area
    latest=m2[-1]
    if latest["low"]>area["high"] or latest["high"]<area["low"]:
        info["reason"]="price_outside_15m_zone";return info
    # Compare a swing confirmed BEFORE the sweep; never use future pivots.
    prior=m2[:-1]
    highs,lows=pivots(prior)
    swings=lows if side=="BUY" else highs
    if not swings:
        info["reason"]="no_confirmed_liquidity_swing";return info
    level=swings[-1][1]
    swept=(latest["low"]<level and latest["close"]>level) if side=="BUY" else (latest["high"]>level and latest["close"]<level)
    if not swept:
        info["reason"]="no_reclaimed_liquidity_sweep";return info
    # Reject a level already swept between its confirmation and this signal.
    pivot_index=swings[-1][0]
    intervening=prior[pivot_index+3:]
    if (any(b["low"]<level for b in intervening) if side=="BUY" else any(b["high"]>level for b in intervening)):
        info["reason"]="liquidity_previously_swept";return info
    if (latest["close"]<=latest["open"] if side=="BUY" else latest["close"]>=latest["open"]):
        info["reason"]="await_directional_confirmation";return info
    # Conservative setup: prior minor swing break + current retest.
    if style=="conservative":
        minor_high=max(x["high"] for x in prior[-6:])
        minor_low=min(x["low"] for x in prior[-6:])
        if (latest["close"]<=minor_high if side=="BUY" else latest["close"]>=minor_low):
            info["reason"]="await_minor_structure_break_and_retest";return info
        info["reason"]="conservative_break_seen_wait_for_retest";return info
    highs15,lows15=pivots(m15[:-1])
    entry=latest["close"]
    stop=latest["low"]-entry*.0002 if side=="BUY" else latest["high"]+entry*.0002
    targets=[p for _,p in (highs15 if side=="BUY" else lows15)
             if (p>entry if side=="BUY" else p<entry)]
    if not targets:
        info["reason"]="no_nearby_15m_swing_target";return info
    target=min(targets) if side=="BUY" else max(targets)
    risk=abs(entry-stop);reward=abs(target-entry)
    if risk<=0 or reward<=0 or reward/risk<1.1:
        info["reason"]="target_too_close_for_risk";return info
    info.update(status="SIGNAL",reason="confirmed_zone_liquidity_sweep",
                side=side,entry=entry,stop=stop,target=target,
                signal_time=latest["time"],liquidity_level=level,rr=round(reward/risk,3))
    return info

def initial():
    return {"version":"structure_scalp_v1","strategy_id":ID,"total_opened":0,"total_closed":0,
            "total_net_usdt":0.,"open":{},"recent_closed":[],"last_scan":None,
            "last_evaluated_candle":None,"day":None,"day_start_equity":BASE,
            "entry_style":"aggressive","accounting":"independent_virtual_1000_usdt_capital"}

def net(side,entry,exit_mark,quantity):
    direction=1 if side=="BUY" else -1
    fill=exit_mark*(1-direction*SLIPPAGE)
    return (direction*(fill-entry)-FEE*(entry+fill))*quantity,fill

def update(state,minutes,mark,now_ms,provenance):
    lab=state.setdefault("structure_scalp_lab",initial())
    if lab.get("version")!="structure_scalp_v1":
        raise ValueError("Unknown structure lab version: history not overwritten")
    if provenance.get("market_type")!="linear_perpetual" or provenance.get("pair")!="XAUTUSDT":
        lab["last_scan"]={"status":"NO_SIGNAL","reason":"wrong_market"};return lab
    m2=aggregate(minutes,2)
    if not m2:return lab
    last_closed=minutes[-1]["time"]+60000
    # Settle only on subsequent closed candles; if stop and target touch same 1m bar, stop wins.
    for key,p in list(lab["open"].items()):
        for b in minutes:
            when=b["time"]+60000
            if when<=p["opened_at_ms"] or when<=p["last_checked_ms"] or when>last_closed:continue
            p["last_checked_ms"]=when
            is_buy=p["side"]=="BUY"
            hit_stop=b["low"]<=p["stop"] if is_buy else b["high"]>=p["stop"]
            hit_target=b["high"]>=p["target"] if is_buy else b["low"]<=p["target"]
            timed_out=when-p["opened_at_ms"]>=4*3600000
            if not (hit_stop or hit_target or timed_out):continue
            exit_mark=p["stop"] if hit_stop else p["target"] if hit_target else b["close"]
            gain,fill=net(p["side"],p["entry"],exit_mark,p["quantity"])
            record={**p,"closed_at_ms":when,"exit":round(fill,7),
                    "net_usdt":round(gain,7),"reason":"stop" if hit_stop else "target" if hit_target else "timeout"}
            lab["recent_closed"]=(lab["recent_closed"]+[record])[-140:]
            lab["total_closed"]+=1
            lab["total_net_usdt"]=round(lab["total_net_usdt"]+gain,8)
            del lab["open"][key]
            break
    candle=m2[-1]["time"]
    if lab["last_evaluated_candle"]==candle:return lab
    lab["last_evaluated_candle"]=candle
    today=dt.datetime.fromtimestamp(now_ms/1000,dt.timezone.utc).date().isoformat()
    if lab["day"]!=today:
        lab["day"]=today;lab["day_start_equity"]=BASE+lab["total_net_usdt"]
    signal=scan(minutes,lab.get("entry_style","aggressive"))
    lab["last_scan"]=signal
    if signal["status"]!="SIGNAL" or lab["open"]:return lab
    equity=BASE+lab["total_net_usdt"]
    if equity<=0 or equity<=lab["day_start_equity"]*(1-DAY_LIMIT):
        signal["status"]="BLOCKED";signal["reason"]="daily_loss_limit";return lab
    side=signal["side"];direction=1 if side=="BUY" else -1
    entry=signal["entry"]*(1+direction*SLIPPAGE)
    stop=signal["stop"];target=signal["target"]
    cost_per_unit=-net(side,entry,stop,1)[0]
    reward_per_unit=net(side,entry,target,1)[0]
    if cost_per_unit<=0 or reward_per_unit<cost_per_unit:
        signal["status"]="BLOCKED";signal["reason"]="after_fee_reward_risk";return lab
    qty=math.floor(min(equity*RISK/cost_per_unit,equity*LEVERAGE/entry)*1e8)/1e8
    if qty<=0:return lab
    trade={"strategy_id":ID,"name":"Gold price structure scalp","family":"price_action",
           "setup":"15m_zone_liquidity_sweep","side":side,"entry":round(entry,9),
           "stop":stop,"initial_stop":stop,"target":target,"quantity":qty,
           "opened_at_ms":candle+120000,"last_checked_ms":candle+120000,
           "signal_candle":candle,"entry_style":lab["entry_style"]}
    lab["open"][ID]=trade
    lab["total_opened"]+=1
    return lab
