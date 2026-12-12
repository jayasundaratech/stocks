"""ONE active strategy: VWAP + EMA8/EMA21 verified paper simulator.

Retires the old 100-rule experiment on the first healthy futures cycle:
settles its open virtual trades using subsequently observed 1m candles, marks
any remaining trials closed at the latest VERIFIED 1m close (simulated costs),
archives the old ledger unchanged except for these explicit closures, and
starts a clean VWAP-only ledger. No realized old losses are erased or passed
off as the new strategy's performance. NEVER submits exchange orders.
"""
import datetime as dt
import math

STRATEGY_ID="VWAP_8_21"
VERSION="vwap_ema8_21_only_v1"
OLD_VERSIONS=("100_strategy_ohlcv_paper_v1",
              "100_strategy_ohlcv_paper_v2_net_2r")
CAPITAL_USDT=1000.
RISK_PER_TRADE=.01
DAILY_LOSS_LIMIT=.03
MAX_LEVERAGE=5.
ENTRY_FEE=.0004
EXIT_FEE=.0004
SLIPPAGE=.0002
MAX_HOLD_MINUTES=240   # Safety limit only; no forced 12m/60m scalp exit.
REENTRY_COOLDOWN_MS=4*60_000
MAX_CLOSED_EVENTS=140
MAX_EVENT_LOG=45

def _finite(x):
    return isinstance(x,(float,int)) and not isinstance(x,bool) and math.isfinite(x)

def _net_exit_per_unit(side,entry,exit_mark):
    """Net per XAUT if closed at observed/hypothetical mark, both fees and slippage."""
    if side not in ("BUY","SELL") or not all(_finite(x) and x>0 for x in (entry,exit_mark)):
        return None
    direction=1 if side=="BUY" else -1
    fill=exit_mark*(1-direction*SLIPPAGE)
    return direction*(fill-entry)-ENTRY_FEE*entry-EXIT_FEE*fill

def _mark_for_net_unit(side,entry,desired_net):
    """Inverse fee/slippage model, including 0-net breakeven stop after partial."""
    if side not in ("BUY","SELL") or not _finite(entry) or entry<=0 or not _finite(desired_net):
        return None
    if side=="BUY":
        level=(desired_net+entry*(1+ENTRY_FEE))/((1-SLIPPAGE)*(1-EXIT_FEE))
        return math.ceil(level*1e8)/1e8
    level=(entry*(1-ENTRY_FEE)-desired_net)/((1+SLIPPAGE)*(1+EXIT_FEE))
    return math.floor(level*1e8)/1e8 if level>0 else None

def _initial():
    return {
        "version":VERSION,"strategy_id":STRATEGY_ID,"last_evaluated_candle":None,
        "day":None,"day_opened":0,"day_closed":0,"day_start_equity":CAPITAL_USDT,
        "total_opened":0,"total_closed":0,"total_net_usdt":0.,
        "open":{},"recent_closed":[],"events":[],"by_strategy":{},"by_setup":{},
        "last_scan":None,"last_exit_ms":None,"last_entry_setup_event":None,
        "accounting":"isolated_1000_usdt_virtual_ledger_1pct_risk_5x_notional_cap",
        "exit_policy":"50pct_at_net_1_5R_then_fee_neutral_breakeven; remaining_50pct_at_net_2_5R; combined_net_2R_if_both_hit",
    }

def _score(lab,trade):
    sid=trade["strategy_id"]
    return lab.setdefault("by_strategy",{}).setdefault(sid,{
        "name":trade.get("name",sid),"family":trade.get("family",""),
        "opened":0,"closed":0,"wins":0,"losses_or_flat":0,"net_usdt":0.0})

def _book_partial(lab,trade,mark,time_ms):
    """Credit only the actual paper fill; never count an unfinished trade as win."""
    net=_net_exit_per_unit(trade["side"],trade["entry"],mark)
    if net is None:
        return
    q=trade["initial_quantity"]*.5
    pnl=net*q
    trade["quantity"]=round(max(0,trade["quantity"]-q),10)
    trade["partial_realized_net_usdt"]=round(trade.get("partial_realized_net_usdt",0)+pnl,8)
    trade["partial_exit_at_ms"]=time_ms
    trade["partial_exit_price"]=round(mark*(1-(1 if trade["side"]=="BUY" else -1)*SLIPPAGE),7)
    trade["partial_taken"]=True
    neutral=_mark_for_net_unit(trade["side"],trade["entry"],0.)
    if neutral:
        # Protective level cannot move backwards, and remaining size's
        # modeled close at breakeven must cover its own fee/slippage.
        trade["stop"]=(max(trade["stop"],neutral) if trade["side"]=="BUY" else
                       min(trade["stop"],neutral))
    lab["total_net_usdt"]=round(lab["total_net_usdt"]+pnl,8)
    lab.setdefault("events",[]).append({
        "kind":"paper_partial","id":STRATEGY_ID,"side":trade["side"],
        "at":time_ms,"net_usdt":round(pnl,6),
        "quantity":q,"reason":"half_at_1_5R_stop_moved_to_fee_neutral"})
    return pnl

def _finish(lab,trade,when_ms,reference_price,reason):
    side=trade["side"]
    net=_net_exit_per_unit(side,trade["entry"],reference_price)
    if net is None:
        raise ValueError("Invalid paper exit price")
    final_pnl=net*trade["quantity"]
    partial=trade.get("partial_realized_net_usdt",0.)
    combined=final_pnl+partial
    direction=1 if side=="BUY" else -1
    exit_fill=reference_price*(1-direction*SLIPPAGE)
    record={
        "strategy_id":trade["strategy_id"],"name":trade.get("name",STRATEGY_ID),
        "family":trade.get("family","vwap_ema_trend"),"side":side,
        "setup":trade.get("setup"),"opened_at_ms":trade["opened_at_ms"],
        "closed_at_ms":when_ms,"entry":trade["entry"],
        "exit":round(exit_fill,7),"initial_stop":trade.get("initial_stop",trade["stop"]),
        "target":trade["target"],"partial_target":trade.get("partial_target"),
        "partial_realized_net_usdt":round(partial,7),
        "original_quantity":trade.get("initial_quantity",trade["quantity"]),
        "net_usdt":round(combined,7),"reason":reason,
        "planned_net_rr":trade.get("planned_net_rr"),
        "policy_version":trade.get("policy_version",lab.get("version")),
        "max_hold_minutes":trade.get("max_hold_minutes"),
        "source_signal_candle":trade.get("signal_candle"),
        "simulation":"virtual_market_close_with_modeled_0_04pct_taker_fee_and_0_02pct_slippage_per_side",
    }
    lab.setdefault("recent_closed",[]).append(record)
    lab["recent_closed"]=lab["recent_closed"][-MAX_CLOSED_EVENTS:]
    lab["total_closed"]+=1
    lab["day_closed"]+=1
    # Partial was booked earlier. Final adds remaining leg ONLY.
    lab["total_net_usdt"]=round(lab["total_net_usdt"]+final_pnl,8)
    stats=_score(lab,trade)
    stats["closed"]+=1
    stats["wins"]+=int(combined>0)
    stats["losses_or_flat"]+=int(combined<=0)
    stats["net_usdt"]=round(stats["net_usdt"]+combined,8)
    if trade.get("setup"):
        one=lab.setdefault("by_setup",{}).setdefault(trade["setup"],{
            "closed":0,"wins":0,"net_usdt":0.})
        one["closed"]+=1;one["wins"]+=int(combined>0)
        one["net_usdt"]=round(one["net_usdt"]+combined,8)
    lab["last_exit_ms"]=when_ms
    return record

def _legacy_settle_and_archive(state,old,minute_bars,now_ms):
    """One-way retirement. Finalize past bars with OLD stop/target policies."""
    legacy=old.get("open",{})
    finished=[]
    for sid,trade in list(legacy.items()):
        for b in minute_bars:
            when=b["time"]+60_000
            if when<=trade["opened_at_ms"] or when<=trade.get("last_checked_ms",0) or when>now_ms:
                continue
            trade["last_checked_ms"]=when
            bull=trade["side"]=="BUY"
            stop_hit=(b["low"]<=trade["stop"] if bull else b["high"]>=trade["stop"])
            target_hit=(b["high"]>=trade["target"] if bull else b["low"]<=trade["target"])
            if stop_hit:
                record=_finish(old,trade,when,trade["stop"],
                               "legacy_ambiguous_stop_first" if target_hit else "legacy_stop")
            elif target_hit:
                record=_finish(old,trade,when,trade["target"],"legacy_target")
            elif when-trade["opened_at_ms"]>=trade.get("max_hold_minutes",12)*60_000:
                record=_finish(old,trade,when,b["close"],"legacy_time_exit")
            else:
                continue
            finished.append(record)
            del legacy[sid]
            break
    # Explicitly close survivors ONLY at latest verified completed 1m
    # price; no future or synthetic in-between candles.
    mark_bar=minute_bars[-1]
    exit_ms=mark_bar["time"]+60_000
    for sid,trade in list(legacy.items()):
        if exit_ms<=trade["opened_at_ms"]:
            continue
        finished.append(_finish(old,trade,exit_ms,mark_bar["close"],
                                "retired_strategy_virtual_market_close"))
        del legacy[sid]
    if legacy:
        raise RuntimeError("Cannot safely retire every old virtual position")
    old["retired_at_ms"]=now_ms
    old["retirement_reason"]="User replaced entire 100-strategy experiment with VWAP+EMA8/21 ONLY"
    old["retirement_closures"]=len(finished)
    state.setdefault("retired_strategy_labs",[]).append(old)
    return len(finished)

def _close_open_trials(lab,minute_bars,now_ms):
    """Subsequent real closed one-minute bars, never intra-bar hindsight."""
    finished=[]
    for sid,trade in list(lab["open"].items()):
        for b in minute_bars:
            when=b["time"]+60_000
            if when<=trade["opened_at_ms"] or when<=trade["last_checked_ms"] or when>now_ms:
                continue
            trade["last_checked_ms"]=when
            bullish=trade["side"]=="BUY"
            stop_hit=b["low"]<=trade["stop"] if bullish else b["high"]>=trade["stop"]
            partial_hit=b["high"]>=trade["partial_target"] if bullish else b["low"]<=trade["partial_target"]
            target_hit=b["high"]>=trade["target"] if bullish else b["low"]<=trade["target"]
            if stop_hit:
                record=_finish(lab,trade,when,trade["stop"],
                              "ambiguous_stop_first" if partial_hit or target_hit else
                              "breakeven_after_partial" if trade["partial_taken"] else "stop")
            elif not trade["partial_taken"] and partial_hit:
                # If 1m high/low touched both 1.5R and 2.5R, sequencing is
                # unknown. Book only 1.5R partial and wait for NEXT minute.
                _book_partial(lab,trade,trade["partial_target"],when)
                continue
            elif trade["partial_taken"] and target_hit:
                record=_finish(lab,trade,when,trade["target"],"runner_target_2_5R")
            elif when-trade["opened_at_ms"]>=trade.get("max_hold_minutes",MAX_HOLD_MINUTES)*60_000:
                record=_finish(lab,trade,when,b["close"],"four_hour_safety_timeout")
            else:
                continue
            finished.append(record)
            del lab["open"][sid]
            break
    return finished

def _size_entry(lab,signal,mark):
    """All eight checklist gates; no size with invalid stop or poor net RR."""
    required=("trend","correct_vwap_side","ema8_ema21_stack",
              "vwap_and_historical_level","confirmation","structural_stop")
    checklist=signal.get("checklist",{})
    if not all(checklist.get(k) is True for k in required):
        return None,"failed_eight_point_entry_checklist"
    side=signal.get("side")
    if side not in ("BUY","SELL"):
        return None,"invalid_trade_side"
    sign=1 if side=="BUY" else -1
    entry=round(mark*(1+sign*SLIPPAGE),9)
    stop=signal.get("invalidation_level")
    if not _finite(stop) or stop<=0 or sign*(entry-stop)<=0:
        return None,"invalid_confirmation_candle_stop"
    stop_pct=abs(entry-stop)/entry
    if stop_pct<.00035 or stop_pct>.012:
        return None,"stop_too_tight_or_too_wide_for_paper"
    per_unit=-_net_exit_per_unit(side,entry,stop)
    if not _finite(per_unit) or per_unit<=0:
        return None,"no_positive_after_cost_risk"
    partial_target=_mark_for_net_unit(side,entry,1.5*per_unit)
    final_target=_mark_for_net_unit(side,entry,2.5*per_unit)
    if not all(_finite(x) and x>0 for x in (partial_target,final_target)):
        return None,"unreachable_positive_2R_target"
    if (sign*(partial_target-entry)<=0 or
            sign*(final_target-partial_target)<=0):
        return None,"incorrect_target_direction"
    budget=max(0.,CAPITAL_USDT+lab["total_net_usdt"])*RISK_PER_TRADE
    equity=max(0.,CAPITAL_USDT+lab["total_net_usdt"])
    qty=min(budget/per_unit,(MAX_LEVERAGE*equity)/entry)
    qty=math.floor(qty*1e8)/1e8
    if qty<=0:
        return None,"zero_position_size"
    initial_risk=qty*per_unit
    if initial_risk>budget+1e-6 or qty*entry>MAX_LEVERAGE*equity+1e-5:
        return None,"paper_risk_or_leverage_cap"
    checklist={**checklist,"net_reward_risk_2":True,"sized_risk_1pct":True}
    return {
        "strategy_id":STRATEGY_ID,"name":signal["strategy_name"],
        "family":"vwap_ema_trend","side":side,"setup":signal["setup"],
        "setup_event":signal["setup_event"],
        "opened_at_ms":signal["time"]+120_000,
        "last_checked_ms":signal["time"]+120_000,
        "signal_candle":signal["time"],
        "entry":entry,"initial_quantity":qty,"quantity":qty,
        "stop":round(stop,8),"initial_stop":round(stop,8),
        "target":final_target,"partial_target":partial_target,
        "partial_taken":False,"partial_realized_net_usdt":0.,
        "planned_net_rr":2.0,"partial_at_net_r":1.5,"runner_at_net_r":2.5,
        "max_hold_minutes":MAX_HOLD_MINUTES,"policy_version":VERSION,
        "notional_usdt":round(qty*entry,6),
        "risk_budget_usdt":round(budget,6),
        "planned_stop_risk_net_usdt":round(initial_risk,7),
        "checklist":checklist,
        "reference_level":signal["reference_level"],"vwap":signal["vwap"],
        "ema8":signal["ema8"],"ema21":signal["ema21"],
    },"ok"

def update_strategy_lab(state,scan,bars_2m,minute_bars,mark,now_ms,provenance):
    """Single authorized VWAP strategy; preserves old research in archive."""
    if not bars_2m or not minute_bars or not _finite(mark) or mark<=0:
        raise ValueError("Missing verified XAUTUSDT closed OHLCV")
    lab=state.setdefault("strategy_lab",_initial())
    candle=bars_2m[-1]["time"]
    closed_ms=candle+120_000
    if not 0<=now_ms-closed_ms<=180_000:
        lab["last_scan"]={"candle":candle,"status":"stale_candle_no_new_entries","new":0,"closed":0}
        return lab
    if (provenance.get("market_type")!="linear_perpetual" or
            provenance.get("pair")!="XAUTUSDT"):
        lab["last_scan"]={"candle":candle,"status":"wrong_futures_market","new":0,"closed":0}
        return lab
    retired=0
    if lab.get("version")!=VERSION:
        if lab.get("version") not in OLD_VERSIONS:
            raise ValueError("Unrecognized previous strategy lab: refusing to discard history")
        retired=_legacy_settle_and_archive(state,lab,minute_bars,now_ms)
        lab=state["strategy_lab"]=_initial()
        lab["previous_100_strategy_lab_retired_at_ms"]=now_ms
        lab["previous_100_strategy_positions_closed"]=retired
    date=dt.datetime.fromtimestamp(now_ms/1000,dt.timezone.utc).date().isoformat()
    if lab["day"]!=date:
        lab["day"],lab["day_opened"],lab["day_closed"]=date,0,0
        lab["day_start_equity"]=CAPITAL_USDT+lab["total_net_usdt"]
    finished=_close_open_trials(lab,minute_bars,now_ms)
    if lab["last_evaluated_candle"]==candle:
        lab["last_scan"]={"candle":candle,"status":"duplicate_not_opened",
                          "new":0,"closed":len(finished),"active":len(lab["open"])}
        return lab
    lab["last_evaluated_candle"]=candle
    reasons=[]
    entry_count=0
    if abs(mark/bars_2m[-1]["close"]-1)>.001:
        reasons.append("mark_drift_over_0_1pct")
    if lab["open"]:
        reasons.append("one_trade_at_a_time")
    if (lab.get("last_exit_ms") is not None and
            now_ms-lab["last_exit_ms"]<REENTRY_COOLDOWN_MS):
        reasons.append("four_minute_reentry_cooldown")
    if (CAPITAL_USDT+lab["total_net_usdt"]<=
            lab["day_start_equity"]*(1-DAILY_LOSS_LIMIT)):
        reasons.append("three_pct_daily_loss_limit")
    candidate=scan.get("candidates",[])
    if any(c.get("strategy_id")!=STRATEGY_ID for c in candidate):
        reasons.append("old_or_unregistered_strategy_signal")
    if len(candidate)>1:
        reasons.append("multiple_signals_for_one_strategy")
    if candidate and not reasons:
        signal=candidate[0]
        if signal.get("time")!=candle:
            reasons.append("noncurrent_signal")
        elif signal.get("setup_event")==lab.get("last_entry_setup_event"):
            reasons.append("duplicate_market_setup")
        else:
            trade,why=_size_entry(lab,signal,mark)
            if trade is None:
                reasons.append(why)
            else:
                lab["open"][STRATEGY_ID]=trade
                lab["last_entry_setup_event"]=signal["setup_event"]
                lab["total_opened"]+=1
                lab["day_opened"]+=1
                _score(lab,trade)["opened"]+=1
                entry_count=1
                lab["events"].append({
                    "kind":"paper_open","id":STRATEGY_ID,"side":trade["side"],
                    "at":closed_ms,"entry":trade["entry"],
                    "stop":trade["stop"],"partial_target":trade["partial_target"],
                    "target":trade["target"],"setup":trade["setup"]})
    report={"candle":candle,
        "status":"evaluated","strategy":STRATEGY_ID,
        "signals":scan.get("signal_count",0),
        "new":entry_count,"closed":len(finished),
        "retired_legacy_open_trades":retired,
        "rejections":reasons,
        "day_opened":lab["day_opened"],"day_closed":lab["day_closed"],
        "active":len(lab["open"]),
        "target_net_reward_risk":2.0,
        "max_hold_minutes_new_trades":MAX_HOLD_MINUTES}
    lab["last_scan"]=report
    lab["events"].extend({"kind":"paper_close","id":t["strategy_id"],
        "side":t["side"],"at":t["closed_at_ms"],"net_usdt":t["net_usdt"],
        "reason":t["reason"]} for t in finished)
    lab["events"]=lab["events"][-MAX_EVENT_LOG:]
    return lab
