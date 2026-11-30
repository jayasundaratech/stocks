# XAUTUSDT · Collaborative AI paper-trading engine

This is a **simulation**. The code has **no exchange trading/order endpoint**, no wallet handling, and never sends orders to Binance. It is designed for the existing [XAUTUSDT 2-minute chart](../xaut-scalp.html) at GitHub Pages.

## Configuration

| Setting | Value |
|---|---|
| Starting paper account | $1,000 |
| Weekly performance goal | +10% (aspirational, no guarantee) |
| Exposure cap | 5× account equity |
| Maximum theoretical per-position stop risk | 1% of equity, including estimated fees/slippage |
| Daily drawdown limit | 3% from UTC start-of-day equity |
| Trading instrument | XAUTUSDT (Binance USDⓈ-M futures **market data only**) |
| Chart / indicators | Completed 2-minute bars reconstructed from 1-minute Binance futures candles |
| Backend schedule | Every 5 minutes nominally (GitHub Actions minimum); actual execution can be late |
| LLM | OpenAI Responses API, default `gpt-4.1-mini` |
| AI budget guard | Up to 48 four-agent cycles / UTC day, configurable |
| Persistence | Separate `paper-state` Git branch |

## Set up

1. Open GitHub repository **Settings → Secrets and variables → Actions → Secrets → New repository secret**. Add `OPENAI_API_KEY` with your OpenAI API key. **Do not put keys into JavaScript, JSON files, commits, issues, or messages.**
2. Optionally set repository **Actions variables** `OPENAI_MODEL` and `MAX_AGENT_CYCLES_PER_DAY`. The default budget allows at most 48 cycles/day; **each cycle calls the model four times**, so APIs incur real charges even though trades are simulated.
3. Ensure repository Settings → Actions → General → **Workflow permissions** allow **Read and write permissions** for the workflow's scoped `contents: write` grant, and the `paper-state` branch accepts the workflow's commits. Keep branch protections compatible.
4. Open **Actions → XAUTUSDT Four-Agent Paper Trader → Run workflow** for the first test. Then check its logs and confirm `paper-trading/state.json` updates on the `paper-state` branch.
5. Visit the [2-minute chart](../xaut-scalp.html) to see account equity, collaborative reports, recent simulated trades and error state.

Scheduled GitHub workflows are **not guaranteed to run exactly on schedule**. This is not suitable for production or live two-minute execution. Its 5-minute cadence creates gaps between observed price ticks; stops are evaluated on completed 1-minute candles fetched since the prior run. If the gap exceeds the retained 500 candles, older unobserved fills are unknown. Do not interpret simulated fills as exchange execution.

## Collaboration

The engine calls four distinct OpenAI roles sequentially. Their discussion transcript is exposed in the chart read-only:

1. **Analyst**: retrieves recently published gold-related headlines from Google News RSS, shares real citations/context and flags macro uncertainty. News retrieval failure is explicitly labeled.
2. **Market Finder**: sees the Analyst's statement and infers market regime using observed candles.
3. **Technical Reader**: sees both preceding agents and reviews EMA 9/21, RSI 14, recent price action and trade quality.
4. **Trader**: sees all prior messages and decides BUY, SELL, CLOSE, or HOLD.

This is conversational reasoning using model API calls; it is **not model weight training**. Historical reports and trades are passed into later cycles as lightweight feedback. Opening a trade also requires at least two of the three preceding agents to endorse the action with at least 60% stated confidence, plus the Trader's confidence of at least 70%.

The deterministic execution layer alone sizes simulated trades, records fees, calculates stop/target prices, enforces the leverage cap and halts on the daily loss limit. An AI cannot override it. At most one position is open at a time. A new position is only opened when no position exists.

## Risk and limitations

- Entries are modeled with adverse 0.02% slippage; exits are also modeled with adverse 0.02% slippage, plus 0.04% estimated taker fee per side. Actual instrument fees, contract rules, margin, liquidations and funding can differ.
- Typical simulated stop: 0.3% price away, target: 0.6% price away. Position size uses the lesser of 1% stop-risk sizing or 5× notional cap. This does not guarantee a maximum realized loss in a gap.
- A stop is evaluated before a target if both would have been touched in the same minute, a conservative assumption. Actual tick-by-tick execution, slippage and missed fills are **not** represented.
- 3% daily loss ceiling means trades stop **after** threshold detection. Realized losses can exceed this ceiling because of price gaps or latency; it is not a guaranteed loss limit.
- OpenAI can decline or provide invalid output. The system fails closed and places no new trade unless all required calls complete.
- No news feed is comprehensive; headlines are not independently verified forecasts. The agent must not invent sources.
- The 10% weekly goal is for performance reporting only. The program never increases risk or forces trades to chase the target.
- Public GitHub Pages and the public `paper-state` branch expose all paper-trade data. No private user data or secrets should be added.

## Test and reset

To reset, manually replace `paper-trading/state.json` **on the paper-state branch only**, using the initial schema shown in the repository history. The engine will refuse a non-paper state schema. Avoid resetting while the scheduled job is running.

The Python script can run locally with `OPENAI_API_KEY` and `PAPER_STATE_PATH` set. Its only Python dependencies are from the standard library.

**Not investment advice.**
