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

    return {
        "timeframe": "2m", "last_closed_candle": latest["time"],
        "ema9": round(ema9, 4), "ema21": round(ema21, 4),
        "utc_day_vwap": round(vwap, 4) if vwap else None,
        "upper_wick_fraction": round(upper_wick, 3),
        "lower_wick_fraction": round(lower_wick, 3),
        "relative_volume": round(relative_volume, 3) if relative_volume is not None else None,
        "structure": "lower_highs_lower_lows" if lower_structure else
                     "higher_highs_higher_lows" if higher_structure else "unconfirmed",
        "candidates": candidates[:5],
        "note": "Candidates for AI review only; no guaranteed entry or automatic execution"
    }
