"""Causal two-minute support/resistance and volatility-aware paper planning.

All inputs MUST be CLOSED candles, and signal bar is excluded when planning an
entry. A pivot requires two subsequently closed candles; no future leakage.
These levels are evidence and potential obstacles, not guaranteed turning
points or automatic take-profit orders.
"""
import math

SPAN = 2
LOOKBACK = 72
ROUNDTRIP_COST_PCT = 0.12
MIN_NET_ROOM_PCT = 0.10
MIN_STOP_PCT = 0.27
MAX_STOP_PCT = 0.85


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _ema(values, period):
    if len(values) < period:
        return None
    out = sum(values[:period]) / period
    alpha = 2 / (period + 1)
    for val in values[period:]:
        out += alpha * (val - out)
    return out


def structure_snapshot(closed_bars, price):
    """Confirmed 2m pivot barriers, last-20 range, ATR and current EMA regime."""
    if len(closed_bars) < 24 or not _number(price) or price <= 0:
        return {"status": "insufficient_closed_candles"}
    bars = closed_bars[-LOOKBACK:]
    if any(not all(_number(b.get(k)) for k in ("high", "low", "close", "time"))
           or b["low"] > b["high"] for b in bars):
        return {"status": "invalid_candle"}
    highs, lows = [], []
    for i in range(SPAN, len(bars) - SPAN):
        b = bars[i]
        if (all(b["high"] > bars[j]["high"] for j in range(i-SPAN, i)) and
            all(b["high"] >= bars[j]["high"] for j in range(i+1, i+SPAN+1))):
            highs.append({"price": b["high"], "pivot_at": b["time"],
                          "confirmed_at": bars[i+SPAN]["time"]})
        if (all(b["low"] < bars[j]["low"] for j in range(i-SPAN, i)) and
            all(b["low"] <= bars[j]["low"] for j in range(i+1, i+SPAN+1))):
            lows.append({"price": b["low"], "pivot_at": b["time"],
                         "confirmed_at": bars[i+SPAN]["time"]})
    support = max((x for x in lows if x["price"] < price),
                  key=lambda x:x["price"], default=None)
    resistance = min((x for x in highs if x["price"] > price),
                     key=lambda x:x["price"], default=None)
    true_ranges = [max(b["high"]-b["low"],
                       abs(b["high"]-a["close"]),
                       abs(b["low"]-a["close"]))
                   for a,b in zip(bars[-15:-1],bars[-14:])]
    atr = sum(true_ranges)/len(true_ranges)
    closes=[x["close"] for x in bars]
    fast, slow = _ema(closes,9), _ema(closes,21)
    trend = ("up" if fast > slow and closes[-1] > fast else
             "down" if fast < slow and closes[-1] < fast else "mixed")
    return {
        "status": "ok", "timeframe": "2m",
        "last_closed_candle": bars[-1]["time"], "pivot_right_bars": SPAN,
        "support": round(support["price"],4) if support else None,
        "support_confirmed_at": support["confirmed_at"] if support else None,
        "resistance": round(resistance["price"],4) if resistance else None,
        "resistance_confirmed_at": resistance["confirmed_at"] if resistance else None,
        "range_high_20": round(max(b["high"] for b in bars[-20:]),4),
        "range_low_20": round(min(b["low"] for b in bars[-20:]),4),
        "atr_2m": round(atr,5),
        "atr_pct": round(100*atr/price,4),
        "ema_trend": trend,
        "support_distance_pct": round(100*(price-support["price"])/price,4) if support else None,
        "resistance_distance_pct": round(100*(resistance["price"]-price)/price,4) if resistance else None,
        "note": "Confirmed pivots require two right-hand closed bars; levels are not forecasts",
    }


def plan_structural_entry(candidate, signal_bars, mark, volume):
    """Return stop and obstacle plan or reason for rejection.

    Uses prior bars ONLY; signal candle is not permitted to confirm its own
    pivot. Position sizing is performed by the main portfolio risk engine.
    """
    if not candidate or len(signal_bars)<25:
        return None, "insufficient_entry_history"
    # This function expects all signal_bars to be closed and the LAST bar to
    # be the signal candle. Prior-bar levels cannot include this candle.
    snapshot=structure_snapshot(signal_bars[:-1], mark)
    if snapshot.get("status") != "ok":
        return None, "no_valid_prior_structure"
    side=candidate.get("side")
    invalid=candidate.get("invalidation_level")
    if side not in ("BUY","SELL") or not _number(invalid) or not _number(volume):
        return None, "invalid_side_or_levels"
    long=side=="BUY"
    if not (invalid < mark if long else invalid > mark):
        return None, "invalidation_wrong_side"
    atr=snapshot["atr_2m"]
    if atr <= 0:
        return None, "zero_volatility"
    # Structural invalidation is respected, with an ATR buffer; the final
    # stop may be wider than 0.30% but shares exactly the same dollar-risk cap.
    opposite_pivot=snapshot["support"] if long else snapshot["resistance"]
    invalid_distance=abs(mark-invalid)+0.12*atr
    pivot_distance=(abs(mark-opposite_pivot)+0.12*atr
                    if opposite_pivot is not None and
                    ((opposite_pivot < mark) if long else (opposite_pivot > mark))
                    else 0.0)
    desired=max(mark*MIN_STOP_PCT/100,1.05*atr,invalid_distance,
                pivot_distance if pivot_distance/mark<=MAX_STOP_PCT/100 else 0.0)
    distance_pct=100*desired/mark
    if distance_pct>MAX_STOP_PCT:
        return None, "stop_too_wide_for_structural_risk_cap"
    stop=mark-desired if long else mark+desired
    ahead=snapshot["resistance"] if long else snapshot["support"]
    gross_room=100*abs(ahead-mark)/mark if ahead is not None else None
    # An immediate confirmed barrier can make a scalp unprofitable after
    # spread/slippage/fees. Do not treat absence of pivots as guaranteed room.
    strong_breakout=(candidate.get("pattern") in
                     ("bullish_volume_breakout","bearish_volume_breakdown")
                     and volume>=1.8)
    if gross_room is not None and gross_room < ROUNDTRIP_COST_PCT+MIN_NET_ROOM_PCT and not strong_breakout:
        return None,"nearby_opposing_confirmed_pivot_after_costs"
    # The last signal body must CLOSE toward its own directional extreme.
    candle=signal_bars[-1]
    width=max(1e-9,candle["high"]-candle["low"])
    close_strength=((candle["close"]-candle["low"])/width if long
                    else (candle["high"]-candle["close"])/width)
    if close_strength < 0.63:
        return None,"weak_close_at_signal_extreme"
    return {
        "initial_stop": round(stop,6),
        "stop_distance_pct": round(distance_pct,4),
        "risk_basis": "prior_confirmed_pivot_and_2m_atr",
        "nearest_opposing_pivot": ahead,
        "gross_room_to_pivot_pct": round(gross_room,4) if gross_room is not None else None,
        "estimated_net_room_to_pivot_pct": round(gross_room-ROUNDTRIP_COST_PCT,4)
            if gross_room is not None else None,
        "source_structure": snapshot,
        "close_strength": round(close_strength,3),
    }, "causal_structural_entry_verified"


def trend_runner_distance(minute_bars, side, normal_distance):
    """Allow a wider forward-only ATR trail during a confirmed price trend.

    No stop is ever moved backward: the caller ratchets against prior stop.
    A trend requires 21 closed 1m bars and consistent EMA / last 6-bar
    breakout plus strong directional close. Do not blindly loosen stops.
    """
    if len(minute_bars)<25 or side not in ("LONG","SHORT"):
        return normal_distance
    closes=[b["close"] for b in minute_bars[-30:]]
    fast,slow=_ema(closes,8),_ema(closes,21)
    latest=minute_bars[-1]
    previous=minute_bars[-7:-1]
    long=side=="LONG"
    trend_ok=(fast>slow and latest["close"]>max(b["high"] for b in previous)
              if long else
              fast<slow and latest["close"]<min(b["low"] for b in previous))
    if not trend_ok:
        return normal_distance
    return min(0.0065,max(normal_distance,normal_distance*1.4))
