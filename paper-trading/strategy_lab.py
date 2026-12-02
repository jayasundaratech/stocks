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
MAX_HOLD_MINUTES = 12
MAX_CLOSED_EVENTS = 140
MAX_EVENT_LOG = 35
MAX_STRATEGIES = 100
TRIAL_VERSION = "100_strategy_ohlcv_paper_v1"


def _valid(x):
    return isinstance(x, (float,int)) and not isinstance(x,bool) and math.isfinite(x)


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
            elif time_ms-trade["opened_at_ms"]>=MAX_HOLD_MINUTES*60000:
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
    if lab.get("version")!=TRIAL_VERSION:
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
    finished=_close_open_trials(lab,minute_bars,now_ms)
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
    objective=max(mark*0.0017,distance*1.05)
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
        entry=mark*(1+sign*SLIPPAGE)
        q=LAB_NOTIONAL_USDT/entry
        lab["open"][sid]={
            "strategy_id":sid,"name":x["strategy_name"],
            "family":x["strategy_family"],"side":side,
            "opened_at_ms":closed_ms,"last_checked_ms":closed_ms,
            "signal_candle":candle,"entry":round(entry,9),
            "quantity":round(q,10),"stop":round(mark-sign*distance,8),
            "target":round(mark+sign*objective,8),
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
        "new":len(new),"closed":len(finished),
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
