# XAUTUSDT 100-strategy high-frequency experimental PAPER lab

This project now registers 100 strategy configurations, not 100 independently validated profitable strategies.

- 36 named strategy types span trend, breakout, pullback, range, reversal, order-flow, session and events
- 64 parameter variants of 16 technical families bring the catalog to 100 identities
- 91 have executable closed OHLCV signal rules under sufficient candle history
- 9 need specialized verified order-book, signed trades, footprint, funding or event data and cannot emit fabricated signals
- Every strategy reports a per-candle status: SIGNAL, NO_SIGNAL, DATA_UNAVAILABLE, ADAPTER_NOT_IMPLEMENTED or INVALID_INDICATOR_INPUT

## Research lab vs main account

The original $1,000 paper account and its 1% shared position risk, 3% daily halt, risk gates and AI Trader decision remain distinct.

The high-frequency research lab is a SEPARATE paper-only ledger that can open one independent $100-notional virtual trial for each strategy signal on the same completed two-minute candle. It does not inherit the AI HOLD decision or the main account's daily loss halt. There is no 100-entries-per-day cap. Up to 100 strategy variants can have concurrent trials, and each may reopen after closure.

Trials exit from later closed one-minute observations by stop, target or a 12-minute time limit. When both stop and target occur within one minute, the stop is selected. Modeled trading costs: 0.04% taker fees per side, 0.02% adverse execution slippage per side. These are assumed virtual fills, NOT real fills, backtested guarantees or achievable account P&L.

Variants are correlated and their separate simulated dollar outcomes MUST NOT be summed as real portfolio performance. Trial P&L and count never change the original account balance. A reported 100 trials is not equivalent to 100 independent profitable setups.

The scanner reports all 100 statuses each 2m cycle, and Agent 2, Agent 3, and Agent 4 receive a strategy shortlist and experimental feedback on subsequent AI cycles. The production AI decision path may still HOLD while this controlled paper lab records trials.

## Offline checks

Run Python compileall on paper-trading and the multi-strategy, agentic-autonomy and role-contract unittest files. GitHub Actions runs the suite automatically on pull requests.

## Source references

- https://www.bit.com/investment-wiki/scalping-trading
- https://www.gate.com/docs/developers/apiv4/en/futures/
- https://ninjatrader.com/trading-platform/free-trading-charts/order-flow-trading/
- https://arxiv.org/abs/1007.2593

No strategy is yet proven profitable on XAUTUSDT, and 100 virtual trades per day is a research target rather than a guarantee.
