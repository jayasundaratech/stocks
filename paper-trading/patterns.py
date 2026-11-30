"""Evidence-only 2-minute setup scanner for XAUTUSDT paper-trading agents.

Only closed two-minute candles are reviewed. Patterns are candidates, never
automatic orders. Price and VWAP are calculated from one validated exchange.
"""
import math


def _ema(closes, period):
    if len(closes) < period:
        return None
    result = sum(closes[:period]) / period
    coefficient = 2 / (period + 1)
    for value in closes[period:]:
        result += coefficient * (value - result)
    return result


def _vwap(minutes):
    """Current UTC-day typical-price volume-weighted average from closed bars."""
    if not minutes:
        return None
    day = minutes[-1]["time"] // 86400000
    daily = [b for b in minutes if b["time"] // 86400000 == day]
    volume = sum(b["volume"] for b in daily)
    if volume <= 0:
        return None
    return sum(((b["high"] + b["low"] + b["close"]) / 3) * b["volume"]
               for b in daily) / volume


def analyze_setups(minutes, bars_2m):
    """Return compact, timestamped, factual candidates without hindsight claims.

    Signals are confirmed using closed 2-minute bars only. The current
    incomplete minute and incomplete 2-minute pair are excluded by caller.
    No setup changes the deterministic risk-management rules.
    """
    if len(bars_2m) < 24 or not minutes:
        return {"candidates": [], "note": "Insufficient closed candles"}

    candles = bars_2m
    latest = candles[-1]
    previous = candles[-2]
    closes = [b["close"] for b in candles]
    ema9 = _ema(closes, 9)
    ema21 = _ema(closes, 21)
    price = latest["close"]
    vwap = _vwap([m for m in minutes if m["time"] <= latest["time"] + 60000])
    if not all(math.isfinite(x) and x > 0 for x in (price, ema9, ema21)):
        return {"candidates": [], "note": "Invalid price or indicators"}

    # Prior full candles, excluding the candidate's signal candle.
    prior = candles[-13:-1]
    prior_high = max(b["high"] for b in prior)
    prior_low = min(b["low"] for b in prior)
    typical_vol = sum(b["volume"] for b in prior[-10:]) / 10
    relative_volume = latest["volume"] / typical_vol if typical_vol > 0 else None

    width = max(latest["high"] - latest["low"], 1e-9)
    upper_wick = (latest["high"] - max(latest["open"], latest["close"])) / width
    lower_wick = (min(latest["open"], latest["close"]) - latest["low"]) / width
    bearish_candle = latest["close"] < latest["open"]
    bullish_candle = latest["close"] > latest["open"]
    # Must reject a level; touching it is not enough.
    near = 0.0012  # 0.12% price proximity around a reference level.
    candidates = []

    def add(kind, side, level, evidence, invalidation):
        candidates.append({
            "pattern": kind, "side": side, "time": latest["time"],
            "price": round(price, 4), "reference_level": round(level, 4),
            "invalidation_level": round(invalidation, 4),
            "relative_volume": round(relative_volume, 3) if relative_volume is not None else None,
            "evidence": evidence, "status": "review_only"
        })

    if vwap and math.isfinite(vwap) and vwap > 0:
        if (bearish_candle and latest["high"] >= vwap * (1 - near)
                and price < vwap and upper_wick >= .2):
            add("bearish_vwap_rejection", "SELL", vwap,
                "Closed bearish 2m candle rejected UTC-day VWAP with upper wick",
                latest["high"])
        if (bullish_candle and latest["low"] <= vwap * (1 + near)
                and price > vwap and lower_wick >= .2):
            add("bullish_vwap_rejection", "BUY", vwap,
                "Closed bullish 2m candle reclaimed UTC-day VWAP with lower wick",
                latest["low"])

    # The latest close must reject EMA9/21 on the correct side, not just touch it.
    if (bearish_candle and price < ema9 and price < ema21
            and latest["high"] >= min(ema9, ema21) * (1 - near)
            and upper_wick >= .15):
        add("bearish_ema_pullback", "SELL", min(ema9, ema21),
            "Closed bearish 2m candle rejected EMA9/21 area", latest["high"])
    if (bullish_candle and price > ema9 and price > ema21
            and latest["low"] <= max(ema9, ema21) * (1 + near)
            and lower_wick >= .15):
        add("bullish_ema_pullback", "BUY", max(ema9, ema21),
            "Closed bullish 2m candle rebounded above EMA9/21 area", latest["low"])

    # Simple closed-candle market structure. Require lower highs AND lower lows
    # for bearish continuation; vice versa for bullish continuation.
    recent = candles[-7:-1]
    first, second = recent[:3], recent[3:]
    lower_structure = (max(b["high"] for b in second) < max(b["high"] for b in first)
                       and min(b["low"] for b in second) < min(b["low"] for b in first))
    higher_structure = (max(b["high"] for b in second) > max(b["high"] for b in first)
                        and min(b["low"] for b in second) > min(b["low"] for b in first))
    if lower_structure and bearish_candle and price < previous["close"]:
        add("bearish_lower_high_continuation", "SELL", prior_high,
            "Prior closed candles have lower swing highs and lows; bearish continuation candle",
            latest["high"])
    if higher_structure and bullish_candle and price > previous["close"]:
        add("bullish_higher_low_continuation", "BUY", prior_low,
            "Prior closed candles have higher swing highs and lows; bullish continuation candle",
            latest["low"])

    # Volume-confirmed direction change / range escape: a decisive second
    # reversal candle can be valid before slow EMA9/21 trend crossover.
    # Price/volume thresholds are screening hypotheses, not proven strategies.
    if len(candles) >= 30 and relative_volume is not None:
        prior_six = candles[-7:-1]
        high_six = max(b["high"] for b in prior_six)
        low_six = min(b["low"] for b in prior_six)
        candle_body = abs(latest["close"]-latest["open"]) / width
        # Two consecutive directional closes reduce single-wick fakeouts.
        bullish_follow = bullish_candle and previous["close"] > previous["open"]
        bearish_follow = bearish_candle and previous["close"] < previous["open"]
        if (bullish_follow and price > high_six and candle_body >= .55
                and relative_volume >= 1.2):
            add("bullish_volume_breakout", "BUY", high_six,
                "Two closed rising 2m bodies with volume confirmation broke the prior six-bar high",
                low_six)
        if (bearish_follow and price < low_six and candle_body >= .55
                and relative_volume >= 1.2):
            add("bearish_volume_breakdown", "SELL", low_six,
                "Two closed falling 2m bodies with volume confirmation broke the prior six-bar low",
                high_six)
        # Recovery from a recent 20-bar extreme; no need for an EMA crossover
        # when prior downtrend is still in effect. Require closing above/below
        # previous bar and a meaningful body rather than an unfinished spike.
        past = candles[-21:-1]
        prior_three = candles[-4:-1]
        if (bullish_follow and min(b["low"] for b in prior_three)
                <= min(b["low"] for b in past) * 1.001
                and price > previous["high"] and candle_body >= .5
                and relative_volume >= 1.2):
            add("bullish_capitulation_reversal", "BUY", previous["high"],
                "Closed two-candle bullish rebound after recent low with significant volume",
                min(b["low"] for b in prior_three))
        if (bearish_follow and max(b["high"] for b in prior_three)
                >= max(b["high"] for b in past) * .999
                and price < previous["low"] and candle_body >= .5
                and relative_volume >= 1.2):
            add("bearish_exhaustion_reversal", "SELL", previous["low"],
                "Closed two-candle bearish rejection from recent high on significant volume",
                max(b["high"] for b in prior_three))

    return {
        "timeframe": "2m", "last_closed_candle": latest["time"],
        "ema9": round(ema9, 4), "ema21": round(ema21, 4),
        "utc_day_vwap": round(vwap, 4) if vwap else None,
        "upper_wick_fraction": round(upper_wick, 3),
        "lower_wick_fraction": round(lower_wick, 3),
        "relative_volume": round(relative_volume, 3) if relative_volume is not None else None,
        "structure": "lower_highs_lower_lows" if lower_structure else
                     "higher_highs_higher_lows" if higher_structure else "unconfirmed",
        "candidates": candidates[:8],
        "note": "Candidates for AI review only; no guaranteed entry or automatic execution"
    }


def audit_unreviewed_closed_candles(minutes, bars_2m, last_reviewed_candle, max_audit=230):
    """Audit past candidates the AI did not evaluate on time; NEVER enter retroactively.

    Historical status only: every signal uses its own already-closed candle
    prefix, and the last current candle is excluded because it is reviewed now.
    """
    if not last_reviewed_candle or len(bars_2m)<25:
        return {"status":"no_prior_cycle","count":0,"candidates":[]}
    old=[(i,b) for i,b in enumerate(bars_2m[:-1])
         if b["time"]>last_reviewed_candle]
    coverage_partial=len(old)>max_audit or (
        bars_2m[0]["time"]>last_reviewed_candle+120000
    )
    old=old[-max_audit:]
    findings=[]
    for idx,bar in old:
        if idx<24:
            continue
        # 2m bar spans [time, time+120000). Any future 1m bars are excluded.
        available_minutes=[x for x in minutes if x["time"]<bar["time"]+120000]
        review=analyze_setups(available_minutes,bars_2m[:idx+1])
        for match in review.get("candidates",[]):
            findings.append({
                "time":bar["time"],"pattern":match["pattern"],"side":match["side"],
                "price":match["price"],"source":"historical_closed_candle",
                "reason":"No AI entry review was recorded for this candle; not an executed trade"
            })
    return {"status":"partial_history" if coverage_partial else "ok",
            "reviewed_since_candle":last_reviewed_candle,
            "audited_candles":len(old),"count":len(findings),
            "candidates":findings[-12:],
            "note":"Retrospective screening only. Historic orders are prohibited."}
