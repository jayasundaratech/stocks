# XAUTUSDT — ONLY VWAP + EMA 8/21 strategy

The active rules-only GitHub trading engine runs **one** experimental strategy. Its two authorized setups are **(1) confirmed pullback/reclaim at VWAP** and **(2) first VWAP-touch rejection after at least six hours without touching VWAP**. Neither a VWAP touch nor a moving-average cross by itself triggers a trade.

## Exact entry checklist

Every virtual entry must pass these eight gates:

1. **Trend** — the prior 24 completed 2m candles have predominantly closed on the directional VWAP side, the EMA21 has an actual slope in that direction, and VWAP crossings are sufficiently rare (no more than two; otherwise choppy).
2. **VWAP side** — last completed 2m close is strictly above VWAP for long or below for short.
3. **EMA stack** — EMA8 > EMA21 > VWAP for long; EMA8 < EMA21 < VWAP for short.
4. **Location** — VWAP confluence with a prior *confirmed* two-left/two-right swing high/low or historic breakout/retest level (within 0.6 ATR); the setup actually pulls to VWAP or first touches it after 180 untouched 2m candles. Missing independent confluence = no entry. No unsourced supply/demand or previous-day-high levels are fabricated.
5. **Confirmation** — a directional completed candle with visible rejection/body. A pullback must reclaim EMA8 after contacting EMA21/VWAP. First touch needs actual wick contact plus a rejection wick. A strong **completed 5m candle closing through VWAP against the proposed direction** blocks entries.
6. **Stop** — far side of the completed confirmation candle plus a small ATR buffer. Stop must be on the correct side of entry and pass the 0.035–1.2% maximum/minimum geometry filter.
7. **Target** — cost-aware net reward/risk: 50% of simulated position at 1.5R and the remaining 50% at 2.5R. Combined payout **if both targets fill** is modeled 2R after both taker fees and adverse entry/exit slippage. Protective stop precedes profit targets on ambiguous 1m OHLCV observations.
8. **Risk and size** — position size = min(1% of VWAP paper-ledger equity divided by modeled stop risk per XAUT, 5× equity gross notional/entry). Only one active VWAP position at a time; four-minute cooldown between trades; 3% daily realized-loss lock.

After the first 1.5R partial, the remaining half's stop advances to a **modeled fee-neutral breakeven** price, not a naively unchanged entry. The 4-hour time stop is a fail-safe, not an intended scalp exit; it can produce less than 2R or a loss. Simulated candles cannot reproduce the true intraminute sequence or actual order fills. Only the later, completed one-minute candles are considered for exits.

## Reliable market context

Gate XAUT_USDT linear futures is preferred and requests **1,800 one-minute candles**, within Gate's documented 2,000-point API maximum, to include the UTC session start, 6–9.5 hours of previous bars, and enough prior context for independent breakout/swing levels. Other exact-XAUT perpetual providers are fallback; every cycle requires the **entire completed UTC session** from 00:00 with no one-minute gaps. If this history is missing, VWAP is **unavailable**, not calculated incorrectly from a rolling subset.

The chart uses EMA8 (not EMA9). The browser's unrelated pattern scanner and the previous 100-strategy catalog/adapter are deleted. The four paid AI agents remain OFF and are not required.

## Retirement of prior strategies

On the **first eligible, verified futures paper cycle**, the previous 100-rule lab's still-open virtual positions are settled using chronological observed subsequent 1m bars against their prior stops and targets; surviving virtual positions are explicitly retired at the most recent verified 1m close, applying simulated fees and slippage.

The full old ledger (including accumulated **negative** net P&L, archived positions/trades and per-strategy history) moves to `retired_strategy_labs` for audit. It is **not wiped**. The active `strategy_lab` starts fresh with `VWAP_8_21` as its sole strategy identity. Old P&L is never mislabeled as performance of the new strategy. The separate original $1,000 paper account remains historical and independent.

### Important

This system trades **virtual positions only**. No exchange orders are placed, an indicator pattern does not guarantee a profitable opportunity, and modeled 2R is only the planned combined reward if both targets execute. There is no promise of a particular frequency, accuracy, or profit.
