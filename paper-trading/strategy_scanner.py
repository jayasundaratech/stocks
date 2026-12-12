"""ONLY active strategy: session VWAP + 8/21 EMA with two setup variants.

1) Confirmed pullback/reclaim at VWAP + pre-existing structure.
2) First confirmed rejection after >=6h without touching session VWAP.

No indicator touch is an entry by itself. All conditions are derived from
COMPLETED, continuous same-venue 1m and 2m OHLCV. No short history proxy,
no 100-strategy catalog, no model votes, no invented previous-day levels.
"""
import math

STRATEGY_ID="VWAP_8_21"
NAME="VWAP + 8/21 EMA"
MIN_2M_BARS=55
FIRST_TOUCH_AWAY_2M=180       # 6 hours of CLOSED 2m candles
REJECTION_WICK_MIN=0.32
SESSION_MS=86_400_000
TWO_MIN_MS=120_000
ONE_MIN_MS=60_000

def _ema(seq,n):
    if len(seq)<n:
        return []
    result=[None]*(n-1)
    value=sum(seq[:n])/n
    result.append(value)
    for x in seq[n:]:
        value=value+(2/(n+1))*(x-value)
        result.append(value)
    return result

def _atr(bars,n=14):
    recent=bars[-n-1:]
    if len(recent)<n+1:
        return 0.
    return sum(max(b["high"]-b["low"],abs(b["high"]-prev["close"]),
                   abs(b["low"]-prev["close"]))
               for prev,b in zip(recent[:-1],recent[1:]))/n

def _vwap_history(bars_2m,minute_bars):
    """Full UTC session VWAP, NEVER 'last 500m' mislabeled as whole session.

    Returns VWAP at close of each 2m candle in the current session. No
    forward prices are included; gaps or missing session origin reject signals.
    """
    end=bars_2m[-1]["time"]+TWO_MIN_MS
    start=((end-1)//SESSION_MS)*SESSION_MS
    session=sorted((x for x in minute_bars
                    if start<=x["time"]<end), key=lambda b:b["time"])
    if not session or session[0]["time"]!=start:
        return None,"missing_full_utc_session_history"
    if session[-1]["time"]+ONE_MIN_MS!=end:
        return None,"missing_completed_utc_session_minute"
    if len(session)!=(end-start)//ONE_MIN_MS or any(
        b["time"]-a["time"]!=ONE_MIN_MS for a,b in zip(session,session[1:])):
        return None,"utc_session_has_candle_gaps"
    cumulative_pv=0.
    cumulative_v=0.
    by_end={}
    for m in session:
        v=float(m["volume"])
        if not math.isfinite(v) or v<0:
            return None,"invalid_volume_in_session"
        cumulative_pv+=(m["high"]+m["low"]+m["close"])/3*v
        cumulative_v+=v
        close_ms=m["time"]+ONE_MIN_MS
        if close_ms%TWO_MIN_MS==0 and cumulative_v>0:
            by_end[close_ms]=cumulative_pv/cumulative_v
    if end not in by_end:
        return None,"no_valid_session_vwap"
    return by_end,"ok"

def _confirmed_levels(prior,side,reference,atr):
    """Past observed 2-left/2-right swing reaction at VWAP, not lookahead."""
    if len(prior)<12:
        return []
    idxs=[]
    # Only use confirmed pivots from candles PRIOR to the candidate's close.
    for i in range(max(2,len(prior)-115),len(prior)-2):
        sample=prior[i-2:i]+prior[i+1:i+3]
        if not len(sample)==4:
            continue
        low=prior[i]["low"]
        high=prior[i]["high"]
        if low<=min(b["low"] for b in sample):
            idxs.append(("demand_or_retest_support",low,i))
        if high>=max(b["high"] for b in sample):
            idxs.append(("supply_or_prior_breakout",high,i))
    # Need one level that ALREADY EXISTS, inside a 0.6-ATR VWAP area.
    return [(label,level,i) for label,level,i in idxs
            if abs(level-reference)<=max(.6*atr,reference*.00005)]

def _strong_five_minute_break(minute_bars,end_ms,vwap,side):
    """Disallow a strong completed 5m cross in the opposite direction."""
    close_5=end_ms//300_000*300_000
    if close_5<=0:
        return False
    subset=[x for x in minute_bars
            if close_5-300_000<=x["time"]<close_5]
    if len(subset)!=5 or any(b["time"]!=close_5-300_000+60_000*i
                            for i,b in enumerate(subset)):
        # Without a reliable 5m confirmation, do not infer rejection.
        return None
    o=subset[0]["open"]
    c=subset[-1]["close"]
    lo=min(b["low"] for b in subset)
    hi=max(b["high"] for b in subset)
    body=abs(c-o)/max(1e-9,hi-lo)
    if side=="BUY":
        return o>vwap and c<vwap and body>=.65
    return o<vwap and c>vwap and body>=.65

def scan_strategies(bars_2m, minute_bars=None, extra_data=None):
    """One strategy evaluated once per *completed* 2m candle, never a trade."""
    coverage={"registered":1,"executable_with_current_data":1 if minute_bars else 0,
              "waiting_for_verified_data":0 if minute_bars else 1,
              "strategy":NAME,
              "method_note":"ONE VWAP+EMA8/21 strategy; two confirmed setups, not separate strategies"}
    info={"coverage":coverage,"candidates":[],"signal_count":0,
          "evaluations":[],"method":"strict_utc_session_vwap_ema8_21"}
    def reject(code,**extra):
        info["evaluations"]=[{"strategy_id":STRATEGY_ID,"status":"NO_SIGNAL",
                              "reason":code,**extra}]
        return info
    if len(bars_2m)<MIN_2M_BARS:
        return reject("insufficient_2m_closed_candles")
    if not minute_bars:
        return reject("missing_session_1m_candles")
    t=[b["time"] for b in bars_2m]
    if any(not isinstance(x,(int,float)) or not math.isfinite(x) for x in t) or any(
            x-y!=TWO_MIN_MS for y,x in zip(t[-MIN_2M_BARS:-1],t[-MIN_2M_BARS+1:])):
        return reject("missing_or_nonchronological_recent_2m_candles")
    end=t[-1]+TWO_MIN_MS
    vmap,problem=_vwap_history(bars_2m,minute_bars)
    if vmap is None:
        return reject(problem)
    session_bars=[b for b in bars_2m if b["time"]+TWO_MIN_MS in vmap]
    if len(session_bars)<25:
        return reject("session_too_young_for_trend")
    c=[b["close"] for b in bars_2m]
    ema8=_ema(c,8)
    ema21=_ema(c,21)
    if not ema21 or ema21[-6] is None:
        return reject("insufficient_ema_warmup")
    latest=bars_2m[-1]
    prior=bars_2m[:-1]
    vwap=vmap[end]
    volatility=_atr(bars_2m)
    if volatility<=0:
        return reject("zero_atr")
    close=latest["close"]
    bullish=ema8[-1]>ema21[-1]>vwap and close>vwap and close>ema8[-1]
    bearish=ema8[-1]<ema21[-1]<vwap and close<vwap and close<ema8[-1]
    if bullish==bearish:
        return reject("emas_not_cleanly_stacked_or_price_wrong_vwap_side",
                      ema8=round(ema8[-1],4),ema21=round(ema21[-1],4),
                      vwap=round(vwap,4))
    side="BUY" if bullish else "SELL"
    direction=1 if bullish else -1

    # Eight-point checklist (items 6–8 are finalized using executed size,
    # stop and AFTER-FEE 2R target in strategy_lab).
    enough_ema_slope=direction*(ema21[-1]-ema21[-6])>=.09*volatility
    recent=bars_2m[-24:]
    vwap_recent=[vmap.get(b["time"]+TWO_MIN_MS) for b in recent]
    if any(v is None for v in vwap_recent):
        return reject("insufficient_recent_session_vwap_context")
    side_closes=sum(direction*(b["close"]-v)>0
                    for b,v in zip(recent,vwap_recent))
    crosses=sum((a["close"]-x)*(b["close"]-y)<0
                for a,b,x,y in zip(recent[:-1],recent[1:],vwap_recent[:-1],vwap_recent[1:]))
    trend=enough_ema_slope and side_closes>=18 and crosses<=2
    if not trend:
        return reject("no_clear_trend_or_choppy_vwap",
                      ema_slope_ok=enough_ema_slope,side_closes=side_closes,
                      vwap_crosses=crosses)
    levels=_confirmed_levels(prior,side,vwap,volatility)
    if not levels:
        return reject("no_independent_historical_level_near_vwap")
    # Prefer an anchored prior breakout/supply level over just nearby support.
    level_name,level,_=sorted(levels,key=lambda x:abs(x[1]-vwap))[0]
    width=max(1e-9,latest["high"]-latest["low"])
    body=abs(latest["close"]-latest["open"])/width
    wick=((min(latest["open"],latest["close"])-latest["low"])/width if bullish
          else (latest["high"]-max(latest["open"],latest["close"]))/width)
    response=(direction*(latest["close"]-latest["open"])>0 and
              (body>=.40 or wick>=REJECTION_WICK_MIN))
    if not response:
        return reject("confirmation_candle_has_no_directional_rejection")
    bad5=_strong_five_minute_break(minute_bars,end,vwap,side)
    if bad5 is None:
        return reject("missing_verified_five_minute_confirmation")
    if bad5:
        return reject("strong_five_minute_close_through_vwap")

    near_ema21=any((b["low"]<=ema21[-k-1] if bullish
                    else b["high"]>=ema21[-k-1])
                   for k,b in enumerate(reversed(bars_2m[-4:-1]),start=0))
    pullback=any((b["low"]<=vmap.get(b["time"]+TWO_MIN_MS,float("-inf"))+.12*volatility
                  if bullish else
                  b["high"]>=vmap.get(b["time"]+TWO_MIN_MS,float("inf"))-.12*volatility)
                 for b in bars_2m[-4:-1])
    breakout_reclaim=(direction*(latest["close"]-ema8[-1])>0 and
                      direction*(bars_2m[-2]["close"]-ema8[-2])<=0 and
                      direction*(latest["close"]-bars_2m[-2]["high" if bullish else "low"])>0)
    setup=None
    if pullback and near_ema21 and breakout_reclaim:
        setup="PULLBACK_VWAP_RECLAIM"

    if not setup and len(session_bars)>=FIRST_TOUCH_AWAY_2M+1:
        # The last 180 COMPLETE bars must have remained on ONE side of
        # THEIR OWN (moving) VWAP. Current candle is first touch.
        preceding=session_bars[-(FIRST_TOUCH_AWAY_2M+1):-1]
        away=all((b["low"]>vmap[b["time"]+TWO_MIN_MS] if bullish
                  else b["high"]<vmap[b["time"]+TWO_MIN_MS])
                 for b in preceding)
        touch=latest["low"]<=vwap if bullish else latest["high"]>=vwap
        strong_wick=wick>=REJECTION_WICK_MIN
        if away and touch and strong_wick:
            setup="FIRST_VWAP_TOUCH_REJECTION"
    if not setup:
        return reject("no_confirmed_pullback_or_first_touch",
                      has_vwap_pullback=pullback,ema21_pullback=near_ema21,
                      reclaimed_ema8=breakout_reclaim)

    # A stop below/above the observed confirming candle; never an imagined
    # earlier pivot. Buffer prevents using the wick itself as the stop.
    stop=(latest["low"]-.07*volatility if bullish
          else latest["high"]+.07*volatility)
    if direction*(close-stop)<=0:
        return reject("invalid_stop_geometry")
    distance=abs(close-stop)
    # Existing, CONFIRMED contrary pivot overhead can invalidate a proposed
    # reward of 1.5R. Ignore pivot behind the entry; never invent clear space.
    barrier_values=[]
    for i in range(max(2,len(prior)-80),len(prior)-2):
        neighbors=prior[i-2:i]+prior[i+1:i+3]
        if bullish and prior[i]["high"]>=max(x["high"] for x in neighbors):
            level_x=prior[i]["high"]
        elif bearish and prior[i]["low"]<=min(x["low"] for x in neighbors):
            level_x=prior[i]["low"]
        else:
            continue
        if direction*(level_x-close)>0:
            barrier_values.append(direction*(level_x-close))
    if barrier_values and min(barrier_values)<1.5*distance:
        return reject("confirmed_opposing_supply_demand_too_close")

    item={"strategy_id":STRATEGY_ID,"strategy_name":NAME,
          "strategy_family":"vwap_ema_trend",
          "pattern":setup,"setup":setup,
          "setup_event":STRATEGY_ID+":"+setup+":"+side+":"+str(latest["time"]),
          "side":side,"time":latest["time"],"price":round(close,7),
          "reference_level":round(level,7),
          "vwap":round(vwap,7),"ema8":round(ema8[-1],7),"ema21":round(ema21[-1],7),
          "atr":round(volatility,7),
          "invalidation_level":round(stop,7),
          "confirmation_candle_time":latest["time"],
          "stop_basis":"far_side_of_completed_confirmation_candle_plus_atr_buffer",
          "context_level_type":level_name,"vwap_crosses_24":crosses,
          "location":"historical_confirmed_pivot_near_session_vwap",
          "score":1.0,"status":"UNVALIDATED_PAPER_SETUP",
          "checklist":{"trend":True,"correct_vwap_side":True,
                       "ema8_ema21_stack":True,"vwap_and_historical_level":True,
                       "confirmation":True,"structural_stop":True,
                       "net_reward_risk_2":None,"sized_risk_1pct":None},
          "evidence":"Closed 2m "+setup+" with complete UTC session VWAP, stacked EMA8/21, historical pivot and confirmation candle"}
    info["candidates"]=[item]
    info["signal_count"]=1
    info["evaluations"]=[{"strategy_id":STRATEGY_ID,"status":"SIGNAL",
                           "side":side,"setup":setup,"time":latest["time"]}]
    return info
