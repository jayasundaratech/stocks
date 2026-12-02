"""High-frequency EXPERIMENTAL PAPER STRATEGY LAB.

This separate research ledger records one simulated trial per qualifying
strategy and candle, allowing many parallel variants. It deliberately does
NOT use the risk-limited $1000 account, and its wins/losses never silently
affect main-account equity. Every entry and exit is simulated at a completed
candle/one-minute print with taker fees and fixed modeled slippage. This is
not actual exchange execution and OHLCV cannot reconstruct bid-ask fills.
"""
import datetime as dt
import math

LAB_NOTIONAL_USDT = 100.0
ENTRY_FEE = .0004
EXIT_FEE = .0004
SLIPPAGE = .0002
MAX_HOLD_MINUTES = 60  # Experimental 1:2 net-RR target needs more room than 12 minutes.
LEGACY_HOLD_MINUTES = 12  # Respect original policy when processing already-open trials.
NET_REWARD_RISK_TARGET = 2.0
MAX_CLOSED_EVENTS = 140
MAX_EVENT_LOG = 35
MAX_STRATEGIES = 100
PREVIOUS_TRIAL_VERSION = "100_strategy_ohlcv_paper_v1"
TRIAL_VERSION = "100_strategy_ohlcv_paper_v2_net_2r"


def _valid(x):
    return isinstance(x, (float,int)) and not isinstance(x,bool) and math.isfinite(x)


def _net_exit_per_unit(side, entry, exit_mark):
    """Modeled net P&L per XAUT at a hypothetical stop/target after both fees.

    The input entry price already includes adverse entry slippage.
    The hypothetical exit mark does NOT include adverse exit slippage.
    """
    if side not in ("BUY", "SELL") or not all(
            _valid(x) and x > 0 for x in (entry, exit_mark)):
        return None
    direction=1 if side=="BUY" else -1
    fill=exit_mark*(1-direction*SLIPPAGE)
    return direction*(fill-entry)-ENTRY_FEE*entry-EXIT_FEE*fill


def _target_for_net_rr(side, entry, stop, multiple=NET_REWARD_RISK_TARGET):
    """Calculate a 2R target using ACTUAL assumed entry and exit fees/slippage.

    For a BUY: net = exit_mark*(1-slip)*(1-fee) - entry*(1+fee).
    For a SELL: net = entry*(1-fee) - exit_mark*(1+slip)*(1+fee).
    A market may NEVER reach the target; target ratio is not win probability.
    """
    if side not in ("BUY", "SELL") or not all(
            _valid(x) and x > 0 for x in (entry, stop, multiple)):
        return None
    direction=1 if side=="BUY" else -1
    if direction*(entry-stop)<=0:
        return None
    stop_net=_net_exit_per_unit(side,entry,stop)
    if stop_net is None or stop_net>=0:
        return None
    desired_reward=multiple*(-stop_net)
    if side=="BUY":
        level=(desired_reward+entry*(1+ENTRY_FEE))/((1-SLIPPAGE)*(1-EXIT_FEE))
        target=math.ceil(level*1e8)/1e8
    else:
        level=(entry*(1-ENTRY_FEE)-desired_reward)/((1+SLIPPAGE)*(1+EXIT_FEE))
        if level<=0:
            return None
        target=math.floor(level*1e8)/1e8
    net=_net_exit_per_unit(side,entry,target)
    if not _valid(target) or target<=0 or net is None or net < desired_reward-1e-7:
        return None
    if direction*(target-entry)<=0:
        return None
    return round(target,8)


def _upgrade_open_trials(lab, now_ms):
    """One-time, explicit forward-only migration for surviving legacy trials.

    Do not reprice or rewrite previous exits; legacy bars are processed under
    the old target/12-minute rule BEFORE this upgrade is applied.
    """
    changed=0
    for trade in lab.get("open",{}).values():
        if trade.get("policy_version")=="net_2r_hold_60m":
            continue
        target=_target_for_net_rr(trade.get("side"),trade.get("entry"),trade.get("stop"))
        if target is None:
            continue  # Keep the original protective exit instead of inventing one.
        trade["original_target_before_upgrade"]=trade.get("target")
        trade["original_max_hold_minutes"]=trade.get("max_hold_minutes",LEGACY_HOLD_MINUTES)
        trade["target"]=target
        trade["max_hold_minutes"]=MAX_HOLD_MINUTES
        trade["planned_net_rr"]=NET_REWARD_RISK_TARGET
        trade["policy_version"]="net_2r_hold_60m"
        trade["policy_migrated_at_ms"]=now_ms
        changed+=1
    if changed:
        lab["rr_migration"]={"at_ms":now_ms,"surviving_trades_retargeted":changed,
                             "note":"forward_only; old fills unchanged; original levels retained"}
    return changed


def _initial():
    return {
        "version":TRIAL_VERSION,"last_evaluated_candle":None,
        "day":None,"day_opened":0,"day_closed":0,
        "total_opened":0,"total_closed":0,"total_net_usdt":0.0,
        "open":{},"recent_closed":[],"events":[],
        "by_strategy":{},"last_scan":None,
        "accounting":"independent_fixed_$100_notional_experiments_not_main_account_equity",
    }


def _finish(lab, trade, when_ms, reference_price, reason):
    side=trade["side"]
    sign=1 if side=="BUY" else -1
    # An adverse exit price and both taker fees apply even if the trial loses.
    exit_price=reference_price*(1-SLIPPAGE if sign>0 else 1+SLIPPAGE)
    q=trade["quantity"]
    pnl=sign*(exit_price-trade["entry"])*q - (
        trade["entry"]*q*ENTRY_FEE+exit_price*q*EXIT_FEE)
    record={
        "strategy_id":trade["strategy_id"],"name":trade["name"],
        "family":trade["family"],"side":side,
        "opened_at_ms":trade["opened_at_ms"],"closed_at_ms":when_ms,
        "entry":trade["entry"],"exit":round(exit_price,6),
        "initial_stop":trade["stop"],"target":trade["target"],
        "planned_net_rr":trade.get("planned_net_rr"),
        "policy_version":trade.get("policy_version","legacy_net_rr_unspecified"),
        "max_hold_minutes":trade.get("max_hold_minutes",LEGACY_HOLD_MINUTES),
        "net_usdt":round(pnl,6),"reason":reason,
        "source_signal_candle":trade["signal_candle"],
        "simulation":"assumed_signal_close_fill_plus_fees_and_slippage",
    }
    lab["recent_closed"].append(record)
    lab["recent_closed"]=lab["recent_closed"][-MAX_CLOSED_EVENTS:]
    lab["total_closed"]+=1
    lab["day_closed"]+=1
    lab["total_net_usdt"]=round(lab["total_net_usdt"]+pnl,6)
    score=lab["by_strategy"].setdefault(trade["strategy_id"],{
        "name":trade["name"],"family":trade["family"],
        "opened":0,"closed":0,"wins":0,"losses_or_flat":0,
        "net_usdt":0.0})
    score["closed"]+=1
    score["wins"]+=int(pnl>0)
    score["losses_or_flat"]+=int(pnl<=0)
    score["net_usdt"]=round(score["net_usdt"]+pnl,6)
    return record


def _close_open_trials(lab, minute_bars, now_ms):
    """Use ONLY minute bars whose closes occurred after each entry."""
    if not minute_bars:
        return []
    finished=[]
    for strategy_id,trade in list(lab["open"].items()):
        for b in minute_bars:
            time_ms=b["time"]+60000
            if (time_ms<=trade["opened_at_ms"] or time_ms<=trade["last_checked_ms"]
                    or time_ms>now_ms):
                continue
            trade["last_checked_ms"]=time_ms
            long=trade["side"]=="BUY"
            stop=trade["stop"]
            target=trade["target"]
            stop_hit=b["low"]<=stop if long else b["high"]>=stop
            target_hit=b["high"]>=target if long else b["low"]<=target
            if stop_hit:
                # A bar that touches both has ambiguous intra-bar ordering:
                # conservatively book the stop, never a hindsight winner.
                record=_finish(lab,trade,time_ms,stop,
                               "ambiguous_stop_first" if target_hit else "stop")
            elif target_hit:
                record=_finish(lab,trade,time_ms,target,"target")
            elif time_ms-trade["opened_at_ms"]>=int(
                    trade.get("max_hold_minutes",LEGACY_HOLD_MINUTES))*60000:
                record=_finish(lab,trade,time_ms,b["close"],"time_exit")
            else:
                continue
            finished.append(record)
            del lab["open"][strategy_id]
            break
    return finished


def update_strategy_lab(state, scan, bars_2m, minute_bars, mark, now_ms, provenance):
    """One market cycle: settle old trials, then open every fresh signal.

    This does not run through the main account's $1000 balance/daily-loss halt.
    There is no 100/day cap, no backfilled fills and no mandatory AI HOLD vote.
    """
    lab=state.setdefault("strategy_lab",_initial())
    if lab.get("version") not in (TRIAL_VERSION,PREVIOUS_TRIAL_VERSION):
        raise ValueError("Unsupported strategy lab schema; do not erase older trials")
    if not bars_2m or not minute_bars or not _valid(mark) or mark<=0:
        raise ValueError("Missing actual closed OHLCV prices for strategy lab")
    candle=bars_2m[-1]["time"]
    closed_ms=candle+120000
    if not 0<=now_ms-closed_ms<=180000:
        lab["last_scan"]={"candle":candle,"status":"stale_signal_no_new_entries"}
        return lab
    utcday=dt.datetime.fromtimestamp(now_ms/1000,dt.timezone.utc).date().isoformat()
    if lab["day"]!=utcday:
        lab["day"],lab["day_opened"],lab["day_closed"]=utcday,0,0
    # Do not simulate exchange-specific contracts from a spot proxy.
    if (provenance.get("market_type") != "linear_perpetual" or
            provenance.get("pair") != "XAUTUSDT"):
        lab["last_scan"]={"candle":candle,"status":"no_verified_xaut_perpetual_feed"}
        return lab
    # First honor all already-observed one-minute candles using the previous
    # position's actual stop/target/timeout. Only surviving positions may
    # receive the new policy; historical trial results remain unchanged.
    finished=_close_open_trials(lab,minute_bars,now_ms)
    migrated=_upgrade_open_trials(lab,now_ms)
    if lab.get("version")==PREVIOUS_TRIAL_VERSION:
        lab["upgraded_from_version"]=PREVIOUS_TRIAL_VERSION
        lab["version"]=TRIAL_VERSION
    if lab["last_evaluated_candle"]==candle:
        lab["last_scan"]={"candle":candle,"status":"duplicate_not_opened",
                          "closed":len(finished),"new":0}
        return lab
    lab["last_evaluated_candle"]=candle
    if abs(mark/bars_2m[-1]["close"]-1)>0.001:
        lab["last_scan"]={"candle":candle,"status":"mark_drift_over_0.1pct",
                          "closed":len(finished),"new":0}
        return lab
    atr_window=bars_2m[-15:]
    tr=[max(b["high"]-b["low"],abs(b["high"]-prior["close"]),
            abs(b["low"]-prior["close"]))
        for prior,b in zip(atr_window[:-1],atr_window[1:])]
    atr=sum(tr)/len(tr) if tr else 0.0
    # This is a known volatility/fee-bearing research convention, not a
    # claim that tiny scalping targets will produce profit after costs.
    distance=min(mark*0.004,max(mark*0.0012,atr*0.7))
    # Profit target is INVERTED from the modeled after-fee stop loss,
    # NOT a fixed ATR multiple. This creates net 2:1 planned reward/risk.
    new=[]
    for x in scan.get("candidates",[]):
        if len(lab["open"])>=MAX_STRATEGIES:
            break
        sid=x["strategy_id"]
        if sid in lab["open"] or x.get("time")!=candle:
            continue
        side=x.get("side")
        if side not in ("BUY","SELL"):
            continue
        sign=1 if side=="BUY" else -1
        entry=round(mark*(1+sign*SLIPPAGE),9)
        stop=round(mark-sign*distance,8)
        target=_target_for_net_rr(side,entry,stop)
        if target is None:
            continue
        q=LAB_NOTIONAL_USDT/entry
        lab["open"][sid]={
            "strategy_id":sid,"name":x["strategy_name"],
            "family":x["strategy_family"],"side":side,
            "opened_at_ms":closed_ms,"last_checked_ms":closed_ms,
            "signal_candle":candle,"entry":round(entry,9),
            "quantity":round(q,10),"stop":stop,
            "target":target,
            "planned_net_rr":NET_REWARD_RISK_TARGET,
            "max_hold_minutes":MAX_HOLD_MINUTES,
            "policy_version":"net_2r_hold_60m",
            "notional_usdt":LAB_NOTIONAL_USDT,
            "signal_score":x.get("score"),
        }
        lab["total_opened"]+=1
        lab["day_opened"]+=1
        score=lab["by_strategy"].setdefault(sid,{
            "name":x["strategy_name"],"family":x["strategy_family"],
            "opened":0,"closed":0,"wins":0,"losses_or_flat":0,
            "net_usdt":0.0})
        score["opened"]+=1
        new.append({"id":sid,"side":side,"at":closed_ms,
                    "entry":round(entry,6),"source":"closed_ohlcv"})
    lab["last_scan"]={
        "candle":candle,"status":"evaluated",
        "supported":scan["coverage"]["executable_with_current_data"],
        "unavailable":scan["coverage"]["waiting_for_verified_data"],
        "signals":scan["signal_count"],
        "new":len(new),"closed":len(finished),"legacy_trades_upgraded":migrated,
        "target_net_reward_risk":NET_REWARD_RISK_TARGET,
        "max_hold_minutes_new_trades":MAX_HOLD_MINUTES,
        "day_opened":lab["day_opened"],"day_closed":lab["day_closed"],
        "active":len(lab["open"])}
    events=lab["events"]
    events.extend({"kind":"paper_open",**x} for x in new)
    events.extend({"kind":"paper_close","id":x["strategy_id"],
                   "side":x["side"],"at":x["closed_at_ms"],
                   "net_usdt":x["net_usdt"],"reason":x["reason"]}
                  for x in finished)
    lab["events"]=events[-MAX_EVENT_LOG:]
    return lab
