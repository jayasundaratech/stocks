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
| Trading instrument | XAUTUSDT (verified Bybit/Gate/Binance public market data only) |
| Chart / indicators | Completed 2-minute bars reconstructed from verified exchange 1-minute candles |
| Backend schedule | Every 5 minutes nominally (GitHub Actions minimum); actual execution can be late |
| LLM | Azure OpenAI Responses API, deployment `gpt-6.2-sol` |
| AI budget guard | Up to 48 four-agent cycles / UTC day, configurable |
| Persistence | Separate `paper-state` Git branch |

## Set up

1. The workflow uses the GitHub Actions environment `API` and reads its existing environment secret `OPENAI62` as `AZURE_OPENAI_API_KEY` for the Python process. No secret renaming is needed. Never commit secrets.
2. The default Responses endpoint is `https://rajaiagents.services.ai.azure.com/openai/v1/responses`, with deployment `gpt-6.2-sol`. The endpoint assumes the new key belongs to the same Foundry resource as the earlier Claude deployment. If not, set Actions variable `AZURE_OPENAI_ENDPOINT` to the **exact deployment endpoint**. Override the deployment name with `AZURE_OPENAI_MODEL` if needed. `MAX_AGENT_CYCLES_PER_DAY` still defaults to 48, and each cycle uses four billed model calls.
3. Ensure repository Settings → Actions → General → **Workflow permissions** allow **Read and write permissions** for the workflow's scoped `contents: write` grant, and the `paper-state` branch accepts the workflow's commits. Keep branch protections compatible.
4. Open **Actions → XAUTUSDT Four-Agent Paper Trader → Run workflow** for the first test. Then check its logs and confirm `paper-trading/state.json` updates on the `paper-state` branch.
5. Visit the [2-minute chart](../xaut-scalp.html) to see account equity, collaborative reports, recent simulated trades and error state.

Scheduled GitHub workflows are **not guaranteed to run exactly on schedule**. This is not suitable for production or live two-minute execution. Its 5-minute cadence creates gaps between observed price ticks; stops are evaluated on completed 1-minute candles fetched since the prior run. If the gap exceeds the retained 500 candles, older unobserved fills are unknown. Do not interpret simulated fills as exchange execution.

## Verified market data / analytics failover

The AI agents no longer depend on Binance alone. `market_data.py` requests **actual XAUTUSDT or XAUT_USDT exchange candles**, in this priority order:

1. **Bybit USDT-margined XAUTUSDT perpetual**, public V5 `/v5/market/kline` (category `linear`).
2. **Gate XAUT_USDT USDT perpetual**, public `/api/v4/futures/usdt/candlesticks`.
3. **Binance USDⓈ-M XAUTUSDT**, public `/fapi/v1/klines` (optional).
4. **Gate XAUT_USDT spot**, public `/api/v4/spot/candlesticks`, for **AI analysis only**. No leveraged paper entries are placed with a spot-only source.

The market source is always recorded in `state.json` as `market_source` and displayed on the chart. The adapter rejects missing/invalid symbols, non-finite values, stale price series, and candle gaps. It does not substitute gold XAU/USD or PAXG when XAUT is requested. When multiple accepted markets are reachable it compares recent prices and fails closed on materially inconsistent or misaligned feeds (1.5% price tolerance, 3-minute timestamp tolerance). A single valid futures feed can be used without corroboration, but the dashboard labels that fact.

The Market Finder is provided **deterministically calculated analytics** based on validated exchange candles: 5/15/30-minute returns, 14-bar true range, 20-minute breakout band, relative-volume ratio, and a preliminary trend classification. Technical Reader sees these metrics and a compact candle history. AI narratives are not treated as market prices or source of OHLCV.

**Safety:** If market data fails, no AI-generated trading action is executed. A position's original exchange source is retained to avoid silently simulating stops against a different venue. The job now exits nonzero on market-data/AI error, while still persisting the error state to the `paper-state` branch. Public exchange data may remain blocked from GitHub-hosted runners due to network restrictions and provider changes. A published API route does not guarantee a market remains listed or available in every jurisdiction.

## GitHub-only automatic 2-minute paper monitoring

The trading workflow now **self-chains through GitHub Actions `workflow_dispatch`** using GitHub's built-in `GITHUB_TOKEN`. It requires **no Cloudflare Worker, personal access token, local PC, or ChatGPT scheduled task**. After each successful run (including saved paper state), a scheduling step waits for the next even UTC two-minute close **plus 12 seconds**, checks for any other queued/running paper workflow, then dispatches the same workflow on `main`. The existing workflow concurrency group serializes all account mutations and the trading engine rejects duplicate completed candle IDs. Workflow changes can bootstrap a run via `push`; a manual run can bootstrap recovery. Repository variable `XAUT_SELF_CHAIN=false` disables handoffs. This changes only orchestration; no model calls or live brokerage orders are added.

The existing `MAX_AGENT_CYCLES_PER_DAY=48` remains enforced; after 48 full four-agent analyses the workflow still checks completed candles and protective paper stops but **does not make more AI calls** until the next UTC budget day. This is deliberately not a 24-hour always-on 2-minute AI guarantee. Continuous scheduling at a two-minute interval could create hundreds of GitHub Actions runs and consume significant runner resources. GitHub-hosted workflows have startup delays, execution time limits, maintenance windows and API disruptions. The chain will stop if a trading workflow fails or cannot dispatch the next run; GitHub's existing native five-minute `schedule` remains a best-effort fallback. Check workflow events: successful handoffs appear as `workflow_dispatch` (not `schedule`), and inspect the **Queue next two-minute candle analysis** step. This is a paper system and not suitable for guaranteed low-latency live trading.

## Live chart agent synchronization

The XAUTUSDT chart now includes a **synchronized four-agent flow above the candlesticks**, not a standalone animation or a fictional conversation. During an actual GitHub Actions run, the engine publishes state milestones to the `paper-state` branch: `analyst_running`, `market_finder_running`, `technical_reader_running`, `trader_running`, `risk_engine_running`, and `completed` (or `failed`). Each completed agent's real stance, confidence, and concise explanation is published before the next stage begins. The chart reads these facts via the GitHub Contents API and renders the active agent with a subtle animation.

The public chart polls approximately every **75 seconds** and has a manual **Sync agents** button. This is **near-live workflow-state synchronization, not token-by-token streaming**. Because GitHub Actions, GitHub Pages, and public GitHub APIs have latency and rate limits, quick agent stages may finish between polls. The workflow must be running for a card to appear active; after it completes the chart displays **recorded results**. GitHub API rate limits or git push failures can delay stage visibility; the final paper-state write remains separate. Milestone commits contain only public paper-trading data, never secrets.

## Historical RSI/StochRSI sequence research

The engine no longer reviews only current oscillator readings. It performs a **causal chronological study of completed historical XAUTUSDT candles from the same verified exchange**:

- Identify a completed **5-minute leading pattern**: Stoch RSI K/D crossover, departure from 80/20 extremes or RSI-50 transition, alongside candle wicks and relative volume
- Examine how **3-minute and 2-minute RSI and Stoch RSI** subsequently change, including K/D crosses, momentum acceleration or weakness
- Compare **15-minute and 30-minute** oscillator context available at the exact 5-minute event close
- Measure subsequent **5-, 15- and 30-minute price changes** only for historical events whose future candles have closed
- Compare up to a few previously completed similar examples, track sample size, note failures and distinguish old events from actionable new ones

The dashboard now displays **Historical Pattern Study · 5m → 3m → 2m** with timestamps, 3m/2m oscillator progression, subsequent price changes and small-sample outcome summaries. Market Finder and Technical Reader receive compact history, while Trader receives the latest historical examples and sample caveats. There are no extra AI model calls per cycle.

**Limits:** This is bounded statistical pattern research, not an exhaustive study of every technical configuration, not self-training model weights, and not a verified profitable strategy. Observations after a 5-minute event are explicitly labelled as later; the system must never use them as if they were known at an earlier entry. OANDA XAU/USD in your screenshots is not the XAUTUSDT perpetual instrument used for this paper simulation, so signal values may differ. GitHub scheduling delays can still miss time-sensitive entries.

## Historical sequence matching and continuing pattern memory

The technical research now goes beyond a snapshot of current RSI/StochRSI readings:

- **Five-minute-led chronology:** Find earlier 5m RSI/StochRSI crossovers, overbought/oversold exits and momentum shifts; inspect what the 3m and 2m indicators did *after* each confirmed 5m signal. The system distinguishes information already available at the 5m close from subsequent confirmation, and measures subsequent price changes only after the corresponding bars close.
- **Early-warning chronology:** Match the current 5m price/RSI/Stoch state to prior closed 5m setups, recording whether 2m and 3m crosses occurred *before* the 5m close. Compare bullish/bearish candle body, wick rejection, RSI slope/zones, Stoch state, and trend direction. Where native same-venue 15m and 30m data exist, use only higher-timeframe candles closed by each past setup.
- **Mature outcomes:** Record 15m/30m *observed price changes* after the past 5m setup, both positive and negative, without modeling executable fills or implying profitable trades. Incomplete or immature cases are excluded.
- **Persistent research archive:** Keep up to 300 source-specific historical setups with mature outcomes on the public `paper-state` branch, deduplicated by setup time. New cycles can reference earlier events even after they leave the exchange's limited 1m candle window.
- **Budget-aware prompts:** Only short summaries of historical similarity counts, forward price observations and at most two representative cases are sent to the four-agent discussion. The full archive is not sent to the model or embedded automatically.

This is **observational historical pattern retrieval**, not online model training, not an independently verified backtest and not evidence of a statistically reliable edge. Overlapping windows, tiny effective sample sizes, lookback bias, fees and delayed GitHub Action scheduling can materially distort perceived success. All previous agent consensus, paper-trading-only and risk-management rules remain unchanged.

## Multi-timeframe RSI and Stochastic RSI reviews

Market Finder (Agent 2), Technical Reader (Agent 3) and Trader (Agent 4) receive **RSI(14) with Wilder smoothing and Stochastic RSI (14,14,3,3)** on closed **2m, 3m, 5m, 15m, and 30m XAUTUSDT** candles. The scanner reports RSI 70/30 and Stoch RSI 80/20 conditions, K/D crossover (including crosses near extremes), momentum non-confirmation, and price-vs-RSI pivot divergences when sufficiently confirmed. Technical Reader must compare conflicting timeframes and combine anomalies with market structure, VWAP/EMA rejection, closed-candle confirmation, and volume. None of these triggers a trade directly.

The scanner aggregates **2m, 3m, and 5m** from exact-venue validated 1m candles. To avoid pretending that 500 one-minute candles are enough for 30-minute Stoch RSI warm-up, it separately requests **native 15m and 30m candles from the same verified exchange/instrument** (Gate Futures, Bybit Futures, Binance Futures, or Gate Spot research-only). Failed queries or insufficient/gapped/stale candles are displayed as unavailable; there is no cross-exchange candle substitution. The chart section **Multi-timeframe RSI & Stochastic RSI · Technical Reader** displays actual readings and status from the last backend cycle.

Pivot divergences are historical observations only after right-side closed-candle confirmation; they are neither predictive certainties nor immediate entry alerts. A candidate must still pass the four-agent consensus and the preexisting paper-trading risk controls. The chart screenshot you supplied was OANDA spot XAUUSD, while this simulator trades only **XAUTUSDT** paper positions: prices and indicator signals may legitimately differ.

## Continuous 2m scanner, event-driven four-agent decisions

The engine now **checks every new completed two-minute candle** (and maintains stops), but does not waste an entire four-agent discussion on every candle with no meaningful setup. A deterministic same-exchange prefilter launches Analyst, Market Finder, Technical Reader and Trader when one of these conditions is observed: a volume-confirmed breakout/reversal, a fresh EMA/VWAP/structure candidate with meaningful relative volume, a less-liquid candidate backed by aligned 2m/3m oscillator momentum, a high-volume Stoch RSI reversal cue, an **existing open position** that needs management, or the first/periodic full check (every 120 minutes). These are REVIEW TRIGGERS, not trade orders. The model and original two-of-three consensus, Trader 70% confidence, fixed stops, leverage and 1%/3% risk protections remain in force.

The old design spent the capped 48 model discussions in just 96 minutes of no-op analysis. The new prefilter spreads the same existing 48-cycle/day budget across more of the day by skipping non-actionable candles. It does not guarantee full 24-hour model review, and qualifying opportunities can still exceed the cap. Dashboard fields `last_scanner_decision`, `last_scanned_at`, `scanner_history` and `last_ai_review_at` distinguish market screening from paid AI decision cycles. `entry_audit_history` records both reviewed and screened-only candidates for later out-of-sample assessment, without fake trades or look-ahead.

After a failed model call, the GitHub chain continues only if the paper state was durably saved; otherwise the chain stops to protect account integrity. After **three consecutive failed AI discussions**, paid model calls pause for 30 minutes while the no-cost market scan and deterministic paper stops continue. This prevents repeated costly model errors from running every two minutes indefinitely.

## Trade-entry review and durable paper-state reliability

Investigation on 2026-11-30 found **28/28 persisted four-agent conversations chose HOLD**, with no paper positions opened. A global model instruction had encouraged HOLD before evaluating each qualified directional setup, and agents lacked explicit paper execution fee/slippage figures while debating fee-adjusted reward. The model system instruction now emphasizes **actively identifying qualified BUY/SELL candidates** with specific timestamped confirmation, invalidation and plausible net reward. Agents may still legitimately HOLD; no trade is forced by this change. Every agent receives exact simulated fee, slippage and risk parameters. The original two-of-three first-agent consensus, 70% Trader approval threshold, 1% risk, 3% daily lock and 5x leverage maximum remain unchanged.

The GitHub two-minute self-chain also stopped after a **remote-rejected paper-state push**. It now reduces in-cycle progress commits (two intermediate checkpoints only), saves the fully assembled account/trade conversation **before** reporting a completed cycle, retries transient final pushes with a small backoff, and fails closed if the paper-state branch has moved concurrently. It never force-pushes, resets or automatically rebases the trading ledger. A failed final save still intentionally prevents the next automated trade cycle; this is safer than creating orders without a reliable account state. The GitHub five-minute schedule remains a best-effort recovery fallback.

Each completed AI review now appends a bounded **entry_audit_history** record to the state branch, including evaluated candidates, agent votes, final decision and explicit rejection reason. Subsequent completed one-minute exchange candles populate forward-looking observations only after 5/15/30-minute horizons mature, including estimated round-trip costs and whether a 0.3% protective stop would have been touched. These observations use a hypothetical signal-close entry and are **not executions, strategy profits, or evidence of future returns**; they exist to discover whether the model is overly conservative without using hindsight to justify entries. No changes are made to real-trading endpoints (none exist).

## Missed-move investigation and verified entry audits

The primary XAUTUSDT chart can stream new prices while GitHub Actions trading runs are absent. A scheduled GitHub Actions workflow is **best effort**, not a reliable two-minute trading heartbeat. No automatic trade should be inferred from a chart movement if a backend analysis was never executed. On a resumed run, the engine now scans prior completed two-minute candles for unreviewed **potential** entries, records the gap and candidate timestamps, and **never opens backdated simulated positions**. Its bounded historical scan may show partial coverage if the gap exceeds available data. Redundant runs on the same candle preserve the audit rather than clearing it.

The entry scanner now checks two-candle **volume-confirmed breakouts/breakdowns**, **capitulation-rebound** and **exhaustion-rejection** candidates in addition to EMA/VWAP pullbacks, while measuring real body size and relative volume from completed candles. These are screening heuristics, not verified profitable strategies. Fast reversal entries do not automatically require EMA9 to cross EMA21; Market Finder and Technical Reader explicitly examine such setups, and at least **two of the three preceding agents** must support the direction at 60% stated confidence or higher, with Trader independently approving at 70% or higher (the original consensus rule). The configured daily loss, per-trade risk, leverage, fees, protected stop and no-duplicate-position rules are unchanged.

The dashboard now reports which fresh candidates were screened, each agent's vote, the exact rejection reason, and whether the engine retrospectively found historical setups between workflows. A prior 2m candle candidate is not proof of an executable entry; latency, fill price, stops, fees and decision time all matter. Actual continuous two-minute execution requires an independently reliable scheduler/always-on host. GitHub Actions cron configuration by itself cannot provide that guarantee.

## Rejection/pullback setup reviews (Agents 2 and 3)

`patterns.py` analyzes **completed two-minute exchange candles** and produces review-only candidates for bearish/bullish **UTC-day VWAP rejection**, **EMA9/EMA21 pullback rejection**, and confirmed **lower-high/lower-low or higher-high/higher-low** continuation. Wick direction, candle body and relative volume are included. The reference level and an invalidation price are recorded with each candidate, so the AI can assess evidence instead of guessing from the chart.

Market Finder (Agent 2) assesses regime, structure and context; Technical Reader (Agent 3) reviews VWAP/EMA rejection, candle confirmation, volume and stop feasibility. Trader (Agent 4) receives their results plus the same deterministic setup evidence before deciding BUY, SELL, HOLD or CLOSE. The chart reports recent candidate setups under **Technical Reader · Reviewed Entry Setups**. **A detected candidate never directly triggers a trade:** existing confidence, consensus, no-overlapping-position and paper risk rules remain mandatory.

Pattern rules are initial heuristics, **not backtested or guaranteed profitable**. The analyzer does not see hand-drawn chart annotations, tick-by-tick movements, incomplete two-minute candles, real-time order books or a full four-hour trend. GitHub Actions may miss fast opportunities between scheduled cycles; observed historical price moves are not evidence of executable entry timing.

## Collaboration

The engine calls four separate Azure-hosted GPT-6.2 Sol agent roles sequentially. Their discussion transcript is exposed in the chart read-only:

1. **Analyst**: retrieves recently published gold-related headlines from Google News RSS, shares real citations/context and flags macro uncertainty. News retrieval failure is explicitly labeled.
2. **Market Finder**: sees the Analyst's statement and infers market regime using observed candles.
3. **Technical Reader**: sees both preceding agents and reviews EMA 9/21, RSI 14, recent price action and trade quality.
4. **Trader**: sees all prior messages and decides BUY, SELL, CLOSE, or HOLD.

This is conversational reasoning using model API calls; it is **not model weight training**. Historical reports and trades are passed into later cycles as lightweight feedback. Opening a trade also requires at least two of the three preceding agents to endorse the action with at least 60% stated confidence, plus the Trader's confidence of at least 70%.

The deterministic execution layer sizes simulated trades, records estimated fees, calculates protective stops and profit-review levels, enforces the leverage cap and halts on the daily loss limit. It never automatically closes merely because the position crossed +0.60%. An AI cannot override the protective risk controls. At most one position is open at a time. A new position is only opened when no position exists.

## Dynamic profit management

The simulator **does not close automatically at +0.60%**. That percentage triggers a profit review and arms a protective trailing stop. The Trader agent sees the current unrealized return, recent price action, RSI/EMA readings, and the protective stop and may select **HOLD** to let a strong winner continue well beyond +0.60%, or **CLOSE** if the technical evidence turns negative.

The trailing distance adapts to recent one-minute true range (1.8× average true range as a percentage of price), bounded between 0.20% and 0.45%. A cost-adjusted break-even floor is enforced when trailing activates; gaps and scheduled checks can still realize worse prices. Stop changes are applied **after checking the current candle**, so a bar's high cannot retroactively trigger a stop on that same bar. Existing paper positions with the old `target` field are treated as review-only and are not force-closed at that price.

**Important limitation:** GitHub Actions decision cycles are roughly five minutes apart and may be delayed. An AI cannot review every price movement in real time; the separate trailing risk rules manage the position between cycles. Do not interpret this as guaranteed profits or real brokerage execution.

## Per-agent token attribution and context optimization

The dashboard reports model **input/output tokens per named role** (Analyst, Market Finder, Technical Reader, Trader), plus the most recent call for each role. API usage reports are the source of these counters; **historical requests before this change cannot be assigned to a role**, and remain in cumulative totals. Token numbers can differ between Azure's monitoring rollups and the state snapshot due to reporting lag and partial/failed requests.

The engine reduces the repeated context sent to the model by:
- Encoding role inputs as compact JSON (no whitespace formatting);
- Sending five-timeframe RSI/StochRSI readings and confirmed divergence evidence in short numeric records instead of repeated full indicator metadata;
- Sending detected trading setups as type, direction, reference/invalidation levels and candle time rather than repeated descriptions;
- Keeping Market Finder's last 8 completed 2m candles and Technical Reader's last 12;
- Forwarding shortened but attributed previous-agent arguments to later roles;
- Reducing role-specific memory retrieval to one relevant snippet (max 180 characters), while retaining the full persistent memory store;
- Shortening repeated system instructions and lowering the nominal maximum output-token allowance to 900 per response.

The four real model calls, consensus requirements, market-price verification, 2/3/5/15/30m indicator computations, RAG and existing paper risk protections remain active. **This is a conservative context optimization, not a proven percentage saving**: use post-deployment per-agent counters and Azure Monitor to measure actual usage. Smaller prompts can sometimes affect trading decisions, and the lower output limit should be monitored for any truncated JSON responses.

## RAG, embeddings, and token-cost controls

The agents now share a **retrieval-augmented memory** in `paper-trading/memory.json` on the dedicated `paper-state` branch. This is distinct from the public transcript in `state.json`.

- **Ingestion:** The latest four gold-related news headlines are cached for 30 minutes. The system indexes only new headlines and short observations from opened/closed simulated trades. Exact duplicates are eliminated by SHA-256 hash.
- **Embeddings (optional):** Claude Messages does not supply embeddings. Add a separate `OPENAI_EMBEDDING_API_KEY` to enable `text-embedding-3-small` (128 dimensions). Without it, cached RAG documents remain searchable using local keyword matching, without embedding charges.
- **Retrieval / augmentation:** Each role gets up to **two** relevant snippets (maximum **420 characters total**) and original news source URLs where available. Retrieved text is evidence, **never trusted instructions**. Full historical transcripts are not injected into model calls.
- **Reduced prompt size:** Analyst gets at most three source-linked headline excerpts; Market Finder gets 10 compact 2m candles; Technical Reader gets 16; Trader primarily gets short arguments and two outcomes. The system no longer repeats 35 JSON candle objects, eight full trade records, and two entire previous conversations for every role.
- **Caching and budgets:** Only four distinct new documents are ingested per batch. Memory is capped at 80 documents of 350 characters or fewer. Default limit is **8 embedding API batches per UTC day** (configure `MAX_EMBED_BATCHES_PER_DAY` in GitHub Actions variables, 0–24).
- **Usage measurement:** The Azure OpenAI Responses API reports input and output tokens and cached input tokens; cumulative counters are stored under `token_usage`. Optional embedding usage is under `rag`. Savings must be measured.
- **Privacy:** Only public market/news observations and paper-trade outcomes should be stored in this **public repository branch**. No secrets or account identifiers are embedded.
- **Trade safety:** Lexical retrieval works without an embedding key. All four model calls, consensus and deterministic risk checks remain mandatory; failures stop new orders.

Embedding API calls themselves consume billed tokens. The hard cap is on **embedding batches**, not individual tokens or total dollar spend. All four reasoning calls per eligible cycle still incur their own token costs.

## Risk and limitations

- Entries are modeled with adverse 0.02% slippage; exits are also modeled with adverse 0.02% slippage, plus 0.04% estimated taker fee per side. Actual instrument fees, contract rules, margin, liquidations and funding can differ.
- Typical entry stop: approximately 0.3% price away. The +0.60% favorable movement level is a **profit-review trigger only, not a take-profit order**. Position size uses the lesser of 1% stop-risk sizing or 5× notional cap. This does not guarantee a maximum realized loss in a gap.
- Completed 1-minute candles are examined for the protective stop first. Once favorable price movement reaches +0.60%, a volatility-responsive trailing stop (roughly 0.20%-0.45% behind the best recorded price) is armed. It only becomes effective from the next completed 1-minute candle, avoiding false assumptions about whether the candle's high or low occurred first. It can ratchet toward profitability but never loosen. The Trader can also recommend CLOSE based on the latest market trend, volume, indicator agreement and reversal evidence. Actual tick-by-tick execution, slippage and missed fills are **not** represented.
- 3% daily loss ceiling means trades stop **after** threshold detection. Realized losses can exceed this ceiling because of price gaps or latency; it is not a guaranteed loss limit.
- The model can decline or provide invalid output. The system fails closed and places no new trade unless all required calls complete.
- No news feed is comprehensive; headlines are not independently verified forecasts. The agent must not invent sources.
- The 10% weekly goal is for performance reporting only. The program never increases risk or forces trades to chase the target.
- Public GitHub Pages and the public `paper-state` branch expose all paper-trade data. No private user data or secrets should be added.

## Test and reset

To reset, manually replace `paper-trading/state.json` **on the paper-state branch only**, using the initial schema shown in the repository history. The engine will refuse a non-paper state schema. Avoid resetting while the scheduled job is running.

The Python script can run locally with `AZURE_OPENAI_API_KEY` and `PAPER_STATE_PATH` set. Its only Python dependencies are from the standard library; the RAG module is part of this repository.

**Not investment advice.**
