"""Provider-agnostic, audited XAUT/USDT minute data for paper simulations.

Uses direct exchange public data, never an LLM-generated price.
Never substitutes PAXG/XAUUSD for XAUT. Data provenance is mandatory.
"""
import datetime as dt
import math
import urllib.parse
import urllib.request
import json

MAX_AGE_MS = 4 * 60_000
MAX_DIFFERENCE = 0.015
MIN_BARS = 60
REQUEST_TIMEOUT = 9

def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": "XAUT-paper-research/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))

def _bar(time, opened, high, low, closed, volume):
    b = {"time": int(time), "open": float(opened), "high": float(high),
         "low": float(low), "close": float(closed), "volume": float(volume)}
    if not all(math.isfinite(v) for v in b.values()):
        raise ValueError("Non-finite market data")
    if b["time"] <= 0 or b["low"] <= 0 or b["volume"] < 0 or not (b["low"] <= min(b["open"], b["close"]) <= max(b["open"], b["close"]) <= b["high"]):
        raise ValueError("Malformed OHLCV market data")
    return b

def binance():
    query = urllib.parse.urlencode({"symbol": "XAUTUSDT", "interval": "1m", "limit": 1500})
    rows = fetch_json("https://fapi.binance.com/fapi/v1/klines?" + query)
    return [_bar(r[0], r[1], r[2], r[3], r[4], r[5]) for r in rows]

def bybit():
    # Source exact XAUTUSDT linear perpetual when listed; invalid symbol fails validation.
    query = urllib.parse.urlencode({"category": "linear", "symbol": "XAUTUSDT", "interval": "1", "limit": "1000"})
    payload = fetch_json("https://api.bybit.com/v5/market/kline?" + query)
    if str(payload.get("retCode")) != "0":
        raise ValueError("Bybit did not confirm XAUTUSDT linear candles")
    # Bybit returns newest first: [startTime, open, high, low, close, volume, turnover].
    return [_bar(r[0], r[1], r[2], r[3], r[4], r[5]) for r in payload["result"]["list"]]

def gate_futures():
    # Gate USDⓈ perpetual candles: "sum" = quote-currency turnover, not
    # contracts volume. Approximate base volume for relative-volume studies.
    query = urllib.parse.urlencode({"contract": "XAUT_USDT", "interval": "1m", "limit": "1800"})
    rows = fetch_json("https://api.gateio.ws/api/v4/futures/usdt/candlesticks?" + query)
    return [_bar(int(r["t"]) * 1000, r["o"], r["h"], r["l"], r["c"],
                 float(r.get("sum", 0)) / float(r["c"])) for r in rows]

def gate():
    # This is XAUT/USDT spot, not futures. Never label it as futures execution.
    query = urllib.parse.urlencode({"currency_pair": "XAUT_USDT", "interval": "1m", "limit": "500"})
    rows = fetch_json("https://api.gateio.ws/api/v4/spot/candlesticks?" + query)
    # Gate: [epoch seconds, quote volume, close, high, low, open, base volume, is_closed].
    return [_bar(int(r[0]) * 1000, r[5], r[3], r[4], r[2],
                 r[6] if len(r) > 6 else 0) for r in rows]

PROVIDERS = [
    # The single VWAP strategy needs the *whole UTC session* and 6–9.5h
    # of untouched candles. Gate futures returns up to 2000 1m candles.
    ("gate_futures", "linear_perpetual", gate_futures),
    ("bybit", "linear_perpetual", bybit),
    ("binance", "linear_perpetual", binance),
    ("gate", "spot_proxy", gate),
]

def get_native_timeframe(provider, timeframe, now_ms):
    """Use the SAME exact XAUT venue as the primary 1m candles, no symbol substitution.

    Fetching fails independently: unavailable oscillator frames are marked
    unavailable without overriding the main validated market data.
    """
    if timeframe not in (15, 30):
        raise ValueError("Native historical frame must be 15m or 30m")
    interval=str(timeframe)
    if provider == "gate_futures":
        query=urllib.parse.urlencode({"contract":"XAUT_USDT","interval":interval+"m","limit":120})
        raw=fetch_json("https://api.gateio.ws/api/v4/futures/usdt/candlesticks?"+query)
        rows=[_bar(int(x["t"])*1000,x["o"],x["h"],x["l"],x["c"],
                   float(x.get("sum",0))/float(x["c"])) for x in raw]
    elif provider == "bybit":
        query=urllib.parse.urlencode({"category":"linear","symbol":"XAUTUSDT",
                                      "interval":interval,"limit":"120"})
        payload=fetch_json("https://api.bybit.com/v5/market/kline?"+query)
        if str(payload.get("retCode"))!="0":
            raise ValueError("Bybit native candle request rejected")
        rows=[_bar(x[0],x[1],x[2],x[3],x[4],x[5])
              for x in payload["result"]["list"]]
    elif provider == "binance":
        query=urllib.parse.urlencode({"symbol":"XAUTUSDT","interval":interval+"m","limit":120})
        raw=fetch_json("https://fapi.binance.com/fapi/v1/klines?"+query)
        rows=[_bar(x[0],x[1],x[2],x[3],x[4],x[5]) for x in raw]
    elif provider == "gate":
        query=urllib.parse.urlencode({"currency_pair":"XAUT_USDT",
                                      "interval":interval+"m","limit":120})
        raw=fetch_json("https://api.gateio.ws/api/v4/spot/candlesticks?"+query)
        rows=[_bar(int(x[0])*1000,x[5],x[3],x[4],x[2],
                   x[6] if len(x)>6 else 0) for x in raw]
    else:
        raise ValueError("Unsupported native provider")
    ms=timeframe*60000
    completed=now_ms//60000*60000
    bars=sorted({x["time"]:x for x in rows
                 if x["time"]%ms==0 and x["time"]+ms<=completed}.values(),
                key=lambda x:x["time"])
    if len(bars)<35:
        raise ValueError("Insufficient native timeframe history")
    if completed-(bars[-1]["time"]+ms)>ms+240000:
        raise ValueError("Native timeframe candles stale")
    if any(b["time"]-a["time"]!=ms for a,b in zip(bars[-35:-1],bars[-34:])):
        raise ValueError("Native timeframe candle gaps")
    return bars


def normalize(rows, now_ms):
    # Only completed one-minute bars, proper UTC minute alignment and sufficient
    # consecutive observations. No stale historical price may trigger a trade.
    minute = now_ms // 60000 * 60000
    out = {}
    for b in rows:
        if b["time"] % 60000 != 0:
            continue
        if b["time"] + 60000 > minute:
            continue
        out[b["time"]] = b
    bars = [out[t] for t in sorted(out)]
    if len(bars) < MIN_BARS:
        raise ValueError("Insufficient completed candles")
    if minute - (bars[-1]["time"] + 60000) > MAX_AGE_MS:
        raise ValueError("Stale last completed candle")
    # Reject missing bars in recent window: prevents fabricating 2m candles.
    latest = bars[-60:]
    if any(b["time"] - a["time"] != 60000 for a,b in zip(latest, latest[1:])):
        raise ValueError("Gaps in recent 1m candles")
    return bars

def summarize_market(bars):
    """Independently computed market metrics; no LLM pricing or fabricated signals."""
    if len(bars) < 60:
        raise ValueError("Not enough bars for trend summary")
    close = bars[-1]["close"]
    closes = [b["close"] for b in bars]
    changes = {str(n) + "m": round(100 * (close / closes[-n - 1] - 1), 4)
               for n in (5, 15, 30) if len(closes) > n}
    recent = bars[-20:]
    prior = bars[-40:-20]
    ranges = [max(b["high"] - b["low"],
                  abs(b["high"] - previous["close"]),
                  abs(b["low"] - previous["close"]))
              for previous, b in zip(bars[-15:-1], bars[-14:])]
    atr14 = sum(ranges) / len(ranges)
    prior_high = max(x["high"] for x in prior)
    prior_low = min(x["low"] for x in prior)
    avg_prior_volume = sum(x["volume"] for x in prior) / max(1, len(prior))
    rel_volume = sum(x["volume"] for x in recent) / max(1e-9, sum(x["volume"] for x in prior))
    trend = ("bullish" if changes.get("15m", 0) > .08 and changes.get("5m", 0) > 0
             else "bearish" if changes.get("15m", 0) < -.08 and changes.get("5m", 0) < 0
             else "range_or_undetermined")
    return {"returns_pct": changes, "atr14_1m": round(atr14, 4),
            "atr_pct": round(100 * atr14 / close, 4),
            "recent_volume_ratio_to_prior_20m": round(rel_volume, 3),
            "prior_20m_high": round(prior_high, 4),
            "prior_20m_low": round(prior_low, 4),
            "breakout": "above_prior_high" if close > prior_high else
                        "below_prior_low" if close < prior_low else "inside_prior_range",
            "rule_based_regime": trend,
            "calculation_note": "Direct price/volume calculations; not AI predictions"}

def get_verified_minutes(now=None):
    now_ms = int((now or dt.datetime.now(dt.timezone.utc)).timestamp()*1000)
    sources = []
    errors = {}
    for name,kind,loader in PROVIDERS:
        try:
            bars = normalize(loader(), now_ms)
            sources.append({"provider": name, "market_type": kind, "bars": bars,
                            "price": bars[-1]["close"], "timestamp": bars[-1]["time"]})
        except Exception as e:
            errors[name] = str(e)[:170]
    # Cross-market sanity check. Do not combine exchanges into one candle series.
    if not sources:
        raise RuntimeError("All exact-XAUT market data sources unavailable: " + str(errors))
    # Prefer perpetual to spot when both available. Spot is distinctly flagged
    # as a proxy for simulated leveraged exposure, NOT a futures execution price.
    primary = sources[0]
    corroborators = [x for x in sources[1:] if abs(x["price"] / primary["price"] - 1) <= MAX_DIFFERENCE
                     and abs(x["timestamp"] - primary["timestamp"]) <= 3*60000]
    other = [x for x in sources[1:] if x not in corroborators]
    # If another healthy provider disagrees materially, skip this trading cycle.
    if other:
        raise RuntimeError("Conflicting XAUT prices across sources: " +
                           str({x["provider"]: round(x["price"],3) for x in sources}))
    evidence = {"provider": primary["provider"], "market_type": primary["market_type"],
                "pair": "XAUTUSDT", "price": primary["price"], "timestamp": primary["timestamp"],
                "validated_sources": [primary["provider"]] + [x["provider"] for x in corroborators],
                "available_sources": len(sources), "checked_at": now_ms,
                "fallback_errors": errors,
                "price_cross_checked": bool(corroborators)}
    return primary["bars"], evidence
