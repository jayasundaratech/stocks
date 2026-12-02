# XAUTUSDT 100-strategy high-frequency experimental PAPER lab

This project now registers 100 strategy configurations, not 100 independently validated profitable strategies.

- 36 named strategy types span trend, breakout, pullback, range, reversal, order-flow, session and events
- 64 parameter variants of 16 technical families bring the catalog to 100 identities
- 91 have executable closed OHLCV signal rules under sufficient candle history
- 9 need specialized verified order-book, signed trades, footprint, funding or event data and cannot emit fabricated signals
- Every strategy reports a per-candle status: SIGNAL, NO_SIGNAL, DATA_UNAVAILABLE, ADAPTER_NOT_IMPLEMENTED or INVALID_INDICATOR_INPUT

## Rules-only execution (AI agents switched off by default)

The active GitHub Actions paper runner sets `PAPER_AI_MODE: off`. **None of the four historical Azure AI agents (Analyst, Market Finder, Technical Reader, Trader) is invoked or required to open, manage or close a virtual strategy-lab trial.** The runner no longer passes model API keys or embedding credentials. Each regular cycle performs verified market-data fetching, deterministic strategy scanning, virtual entry/exit logic, protective-stop checks, and durable GitHub state persistence. The automated two-minute cycle scheduler stays active.

The original AI-assisted $1,000 paper account is **not** issued new AI decisions/entries in this mode; it still receives deterministic protective-stop and daily loss checks if legacy positions exist. Historical AI conversations and cumulative token usage remain stored **for audit**, not as newly generated decisions. The dashboard labels AI agents disabled and presents rules-only scanner/trade results. The main paper-account and independent strategy-lab balance remain separate.

The legacy four-agent implementation remains in source, but the active hosted workflow intentionally supplies neither `PAPER_AI_MODE=on` nor model credentials. An explicit future decision and workflow change would be required to restore it. Simply switching the chart does not run AI models.

## Research lab vs main account

The original $1,000 paper account and its 1% shared position risk, 3% daily halt, risk gates and AI Trader decision remain distinct.

The high-frequency research lab is a SEPARATE paper-only ledger that can open one independent $100-notional virtual trial for each strategy signal on the same completed two-minute candle. It does not inherit the AI HOLD decision or the main account's daily loss halt. There is no 100-entries-per-day cap. Up to 100 strategy variants can have concurrent trials, and each may reopen after closure.

Under the updated `net_2r_hold_60m` policy, new trials exit from subsequent completed one-minute bars by protective stop, a **planned 1:2 net reward:risk target**, or a **60-minute maximum hold**, whichever is reached first. A planned 1:2 ratio is **not** guaranteed on realized trades: time exits can lose, exchange gaps can worsen exits, and even simulated fills assume execution at the stop/target mark. When both stop and target occur in one minute, the stop is selected.

The 2R target is computed from the **actual modeled entry after adverse entry slippage**, the fixed protective stop, both taker fees (0.04% per side), and adverse exit slippage (0.02% per side). Target price is inverted to yield at least two times the estimated net loss if the stop is hit. Consequently the gross target price must travel **further** than 2× the raw entry-to-stop distance to cover estimated costs.

Existing open v1 trials are migrated **forward only**: the engine first processes previously completed minutes against their old stop/target/12-minute rule, then recalculates the 2R target and extends the time limit for survivors. Original targets and migration timestamps are retained for auditing. Already closed v1 results are never rewritten. Closed records include the applicable policy version and planned ratio. The original, independently managed $1,000 paper account is not modified by this lab-specific change.

These are assumed virtual fills, NOT real fills, backtested guarantees or achievable account P&L.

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
