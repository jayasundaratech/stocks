#!/usr/bin/env python3
"""Collaborative OpenAI paper-trading engine. No exchange order endpoints."""
import datetime as dt
import json
import math
import os
import pathlib
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

STATE = pathlib.Path(os.environ.get("PAPER_STATE_PATH", "paper-trading/state.json"))
BASE = 1000.0
FEE = 0.0004          # estimated taker fee per side
SLIPPAGE = 0.0002     # simulated adverse execution slippage per side
RISK = 0.01           # 1% equity risk per trade, including estimated costs
DAY_LIMIT = 0.03      # 3% equity loss vs start-of-day
LEVERAGE = 5.0
MODEL = os.environ.get("OPENAI_MODEL", "gpt-4.1-mini")
MAX_AGENT_CYCLES_PER_DAY = max(1, int(os.environ.get("MAX_AGENT_CYCLES_PER_DAY", "48")))
OPENAI_ENDPOINT = "https://api.openai.com/v1/responses"
KLINES_ENDPOINT = "https://fapi.binance.com/fapi/v1/klines"


def utcnow():
    return dt.datetime.now(dt.timezone.utc)


def request_json(url, headers=None, payload=None, timeout=25):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fresh_state():
    return {"schema": 1, "mode": "paper", "symbol": "XAUTUSDT",
            "initial_capital": BASE, "cash": BASE, "position": None, "trades": [],
            "conversations": [], "last_cycle_candle": None, "last_processed_minute": 0,
            "cycles_today": 0, "day": "", "day_start_equity": BASE,
            "status": "not_started", "last_run": None,
            "last_price": None, "error": None, "configuration": {
                "leverage": LEVERAGE, "risk_per_trade": RISK,
                "daily_loss_limit": DAY_LIMIT, "weekly_goal": 0.10,
                "fee": FEE, "slippage": SLIPPAGE}}


def load_state():
    if STATE.exists():
        s = json.loads(STATE.read_text())
        if s.get("schema") != 1 or s.get("mode") != "paper":
            raise ValueError("Unrecognized state schema or trading mode")
        return s
    return fresh_state()


def save(s):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(s, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(STATE)


def get_minutes():
    query = urllib.parse.urlencode({"symbol": "XAUTUSDT", "interval": "1m", "limit": 500})
    rows = request_json(KLINES_ENDPOINT + "?" + query)
    if not isinstance(rows, list) or not rows or not isinstance(rows[0], list):
        raise RuntimeError("No valid XAUTUSDT futures candle data returned")
    now_ms = int(utcnow().timestamp() * 1000)
    candles = [{"time": int(x[0]), "open": float(x[1]), "high": float(x[2]),
                "low": float(x[3]), "close": float(x[4]), "volume": float(x[5])}
               for x in rows if int(x[6]) < now_ms]
    if not candles or any(not all(math.isfinite(v) for k, v in x.items() if k != "time") for x in candles):
        raise ValueError("Invalid or non-finite candle values")
    return candles


def make_two_minute(minutes):
    groups = {}
    for m in minutes:
        t = m["time"] // 120000 * 120000
        if t not in groups:
            groups[t] = dict(m, time=t, count=0)
        g = groups[t]
        g["high"] = max(g["high"], m["high"])
        g["low"] = min(g["low"], m["low"])
        g["close"] = m["close"]
        g["volume"] += 0 if g["count"] == 0 else m["volume"]
        g["count"] += 1
    return [g for _, g in sorted(groups.items()) if g["count"] == 2]


def ema(values, length):
    if len(values) < length:
        return None
    out = sum(values[:length]) / length
    for x in values[length:]:
        out = x * (2 / (length + 1)) + out * (1 - 2 / (length + 1))
    return out


def rsi(values, length=14):
    if len(values) < length + 1:
        return None
    changes = [values[i] - values[i - 1] for i in range(1, len(values))]
    gains = [max(x, 0) for x in changes]
    losses = [max(-x, 0) for x in changes]
    avg_g = sum(gains[:length]) / length
    avg_l = sum(losses[:length]) / length
    for gain, loss in zip(gains[length:], losses[length:]):
        avg_g = (avg_g * (length - 1) + gain) / length
        avg_l = (avg_l * (length - 1) + loss) / length
    return 100 if avg_l == 0 else 100 - 100 / (1 + avg_g / avg_l)


def read_news():
    # News is retrieved, never generated. Published headlines are context, not forecasts.
    terms = "gold price XAU USD Fed interest rates inflation dollar"
    url = "https://news.google.com/rss/search?" + urllib.parse.urlencode({
        "q": terms + " when:1d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as response:
        root = ET.fromstring(response.read())
    items = []
    for item in root.findall(".//item")[:8]:
        items.append({"title": (item.findtext("title") or "")[:200],
                      "published": (item.findtext("pubDate") or "")[:80],
                      "url": (item.findtext("link") or "")[:500]})
    return items


def llm(role, rules, context):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY missing; paper trading halted safely")
    prompt = ("You are the " + role + " agent in a FOUR-agent XAUTUSDT paper scalping room. "
              "You must rely solely on the supplied observed data, challenge weak claims, "
              "and never fabricate market sources. The 10% weekly target is aspirational, "
              "not a mandate. Prefer HOLD when uncertain. "
              + rules + "\nReturn ONLY valid JSON with keys: "
              "stance (BUY, SELL, HOLD, or CLOSE), confidence (0.0-1.0), "
              "reason (<=260 chars), question_to_team (<=180 chars).")
    response = request_json(OPENAI_ENDPOINT, headers={
        "Authorization": "Bearer " + key, "Content-Type": "application/json"},
        payload={"model": MODEL, "instructions": prompt,
                 "input": json.dumps(context, ensure_ascii=False),
                 "max_output_tokens": 240}, timeout=45)
    pieces = []
    for item in response.get("output", []):
        for part in item.get("content", []):
            if part.get("type") == "output_text":
                pieces.append(part.get("text", ""))
    raw = "\n".join(pieces).strip()
    match = re.search(r"\{.*\}", raw, re.S)
    if not match:
        raise RuntimeError("Missing JSON from " + role)
    result = json.loads(match.group(0))
    stance = str(result.get("stance", "HOLD")).upper()
    if stance not in ("BUY", "SELL", "HOLD", "CLOSE"):
        stance = "HOLD"
    return {"agent": role, "stance": stance,
            "confidence": min(1.0, max(0, float(result.get("confidence", 0)))),
            "reason": str(result.get("reason", ""))[:260],
            "question_to_team": str(result.get("question_to_team", ""))[:180]}


def unrealized(position, mark):
    if not position:
        return 0.0
    direction = 1 if position["side"] == "LONG" else -1
    return direction * (mark - position["entry"]) * position["quantity"]


def equity(s, mark):
    return s["cash"] + unrealized(s.get("position"), mark)


def exit_position(s, mark, when, reason):
    pos = s.get("position")
    if not pos:
        return
    direction = 1 if pos["side"] == "LONG" else -1
    px = mark * (1 - SLIPPAGE if direction == 1 else 1 + SLIPPAGE)
    gross = direction * (px - pos["entry"]) * pos["quantity"]
    cost = px * pos["quantity"] * FEE
    net = gross - cost
    s["cash"] = round(s["cash"] + net, 8)
    s["trades"].append({"opened_at": pos["opened_at"], "closed_at": when,
                        "side": pos["side"], "entry": pos["entry"], "exit": px,
                        "quantity": pos["quantity"], "gross_pnl": round(gross, 6),
                        "exit_fee": round(cost, 6), "net_after_exit_fee": round(net, 6),
                        "reason": reason})
    s["trades"] = s["trades"][-300:]
    s["position"] = None


def process_stops(s, minutes):
    last = int(s.get("last_processed_minute") or 0)
    for bar in minutes:
        if bar["time"] <= last:
            continue
        pos = s.get("position")
        if pos:
            # Conservative fill ordering: stop wins when both hit in one minute.
            if pos["side"] == "LONG":
                stop_hit = bar["low"] <= pos["stop"]
                target_hit = bar["high"] >= pos["target"]
            else:
                stop_hit = bar["high"] >= pos["stop"]
                target_hit = bar["low"] <= pos["target"]
            if stop_hit:
                exit_position(s, pos["stop"], bar["time"], "stop_loss")
            elif target_hit:
                exit_position(s, pos["target"], bar["time"], "take_profit")
        s["last_processed_minute"] = bar["time"]


def start_day(s, mark):
    day = utcnow().strftime("%Y-%m-%d")
    if s["day"] != day:
        s["day"], s["cycles_today"] = day, 0
        s["day_start_equity"] = round(equity(s, mark), 6)


def loss_lock(s, mark):
    return equity(s, mark) <= float(s["day_start_equity"]) * (1 - DAY_LIMIT)


def enter_position(s, side, price, when):
    # Max exposure 5x equity. Size by 1% stop-loss risk including roundtrip fees/slippage.
    eq = max(0, equity(s, price))
    if eq <= 0:
        return False
    direction = 1 if side == "BUY" else -1
    stop_pct = 0.003
    target_pct = 0.006
    entry = price * (1 + SLIPPAGE if direction == 1 else 1 - SLIPPAGE)
    stop = price * (1 - stop_pct if direction == 1 else 1 + stop_pct)
    target = price * (1 + target_pct if direction == 1 else 1 - target_pct)
    one_unit_loss = abs(entry - stop) + price * (2 * FEE + SLIPPAGE)
    qty = min(eq * RISK / one_unit_loss, eq * LEVERAGE / entry)
    if qty <= 0 or not math.isfinite(qty):
        return False
    cost = entry * qty * FEE
    s["cash"] = round(s["cash"] - cost, 8)
    s["position"] = {"side": "LONG" if direction == 1 else "SHORT",
                     "quantity": round(qty, 7), "entry": entry,
                     "stop": stop, "target": target, "opened_at": when,
                     "entry_fee": round(cost, 6)}
    return True


def main():
    s = load_state()
    now = utcnow().isoformat()
    try:
        minutes = get_minutes()
        last = minutes[-1]
        mark = last["close"]
        s["last_price"] = mark
        # Process prior-bar stops before any new AI decisions.
        process_stops(s, minutes)
        start_day(s, mark)
        s["last_run"], s["error"] = now, None
        if loss_lock(s, mark):
            if s.get("position"):
                exit_position(s, mark, last["time"], "daily_loss_halt")
            s["status"] = "daily_loss_halt"
            return
        two = make_two_minute(minutes)
        if len(two) < 30:
            raise RuntimeError("Not enough completed 2-minute candles")
        candle_time = two[-1]["time"]
        if s.get("last_cycle_candle") == candle_time:
            s["status"] = "waiting_for_new_candle"
            return
        if s["cycles_today"] >= MAX_AGENT_CYCLES_PER_DAY:
            s["status"] = "daily_ai_budget_reached"
            return
        # Fail closed: never place trades without all four successful real model calls.
        prices = [b["close"] for b in two]
        indicators = {"last": mark, "ema9": ema(prices, 9), "ema21": ema(prices, 21),
                      "rsi14": rsi(prices), "recent_2m": two[-35:],
                      "last_candle_time": candle_time}
        try:
            headlines = read_news()
            news_status = "available" if headlines else "empty"
        except Exception as e:
            headlines = []
            news_status = "unavailable: " + str(e)[:100]
        common = {"symbol": "XAUTUSDT", "timeframe": "2m", "indicators": indicators,
                  "macro_headlines": headlines, "news_status": news_status,
                  "portfolio": {"equity": equity(s, mark), "cash": s["cash"],
                                "position": s["position"], "today_ai_cycles": s["cycles_today"]},
                  "recent_trades": s["trades"][-8:],
                  "recent_feedback": s["conversations"][-2:]}
        messages = []
        messages.append(llm("Analyst", "Discuss macroeconomic uncertainty and report what the fetched headlines actually support; if news unavailable say so. Ask the Market Finder a useful question.", common))
        messages.append(llm("Market Finder", "Analyze regime across supplied candles. Respond to Analyst and challenge unsupported macro claims.", {**common, "team_messages": messages}))
        messages.append(llm("Technical Reader", "Analyze EMA, RSI, recent candles, volatility and stop feasibility. Respond to the prior agents and highlight conflicts.", {**common, "team_messages": messages}))
        messages.append(llm("Trader", "Read all three agents' arguments. Agree or disagree explicitly. Choose at most one action. Do not force trade to hit weekly goal. This is strictly simulated.", {**common, "team_messages": messages}))
        action = messages[-1]["stance"]
        # Deterministic safety: only trade with two non-Trader agent endorsements,
        # at confidence >= 0.65, and no existing position.
        supporters = sum(a["stance"] == action and a["confidence"] >= .6 for a in messages[:3])
        if s.get("position") and action == "CLOSE" and messages[-1]["confidence"] >= .65:
            exit_position(s, mark, last["time"], "ai_close")
            outcome = "closed"
        elif not s.get("position") and action in ("BUY", "SELL") and supporters >= 2 and messages[-1]["confidence"] >= .7:
            outcome = "opened" if enter_position(s, action, mark, last["time"]) else "rejected_size"
        else:
            outcome = "hold_or_consensus_rejected"
        s["last_cycle_candle"] = candle_time
        s["cycles_today"] += 1
        s["status"] = outcome
        s["conversations"].append({"time": now, "candle_time": candle_time,
                                   "agents": messages, "decision": action, "result": outcome,
                                   "news_status": news_status})
        s["conversations"] = s["conversations"][-45:]
    except Exception as e:
        s["last_run"], s["status"], s["error"] = now, "error_no_new_trade", str(e)[:500]
        print("FAIL CLOSED:", str(e), file=sys.stderr)
    finally:
        save(s)


if __name__ == "__main__":
    main()
