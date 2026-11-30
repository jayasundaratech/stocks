# Two-minute JavaScript alternatives — no Cloudflare deployment

There are **two separate modes** in this repository:

1. **Public browser scanner** (`xaut-scalp.html` + `paper-trading/browser-scanner.js`). Automatically screens every **completed 2-minute** XAUTUSDT candle while the chart tab is active. Reads Gate Futures 1-minute candles already streaming into the chart, calculates deterministic EMA, RSI(14), Stoch RSI(14,14,3,3) on 2m/3m/5m/15m/30m **where history is sufficient**, and highlights volume breakouts, capitulation rebounds and EMA pullbacks. **No model credentials, no AI-agent calls, no orders.** The four real Azure AI agents shown elsewhere on the page are separate.
2. **Local Node.js GitHub scheduler** (`automation/local/start-scheduler.mjs`). Runs on an always-on Windows PC/Linux server and starts the existing **four-agent Azure AI paper workflow** every two minutes if no run is queued/active and at least 90 seconds have passed since the latest start. It relies on the same GitHub workflow and its stored Azure environment secret, preserving the paper account and risk rules. **No Cloudflare account or worker deployment needed.**

## Quick start on Windows — real AI agent runs every 2 minutes

Prerequisites: Node.js 20+, GitHub CLI (`gh`), a running Windows PC, and the repository downloaded/cloned. Sign into GitHub CLI securely:

```powershell
gh auth login
gh auth status
git clone https://github.com/jayasundaratech/stocks.git
cd stocks
node automation/local/start-scheduler.mjs
```

If the repository is already cloned, use `git pull` instead of `git clone`. The script securely reads the GitHub CLI credential via `gh auth token`; it does not echo or save the token. Your GitHub identity must have permission to view and dispatch the repository's Actions workflows. Alternatively, supply a fine-grained PAT with repository **Actions: read/write** as `GITHUB_WORKFLOW_TOKEN` in a private process environment (not in Git, scripts, or the browser).

Keep the terminal open and **prevent the machine from sleeping**. Use Windows Task Scheduler to launch `node <absolute path to stocks\\automation\\local\\start-scheduler.mjs>` at user logon if you need restarts; configure the working directory to the repository root and confirm the task has access to the same GitHub CLI credential. Do **not** run multiple instances. The script logs dispatch/skip outcomes without printing credentials.

This is not a hosted service: **if Windows is asleep, offline, or Node stops, the four AI agents won't run**. GitHub workflow startup and model response times can also exceed two minutes. For guaranteed low-latency entries, run the full scanner and paper execution engine on a continuously connected server rather than dispatching GitHub Actions per candle.

## Important cost and risk limit

The existing backend default is `MAX_AGENT_CYCLES_PER_DAY=48`: this permits only 48 new full four-agent analyses per UTC day, even when triggered every two minutes. A full 24 hours at two-minute cadence would permit 720 cycles / 2,880 model calls. The budget was **not increased**. Higher limits can substantially increase Azure AI model and GitHub Actions charges. Paper orders never become live exchange orders.

The browser scanner does not automatically execute the GitHub paper trader or approve a trade. It does not secretly send your Azure credentials to visitors, and it cannot keep scanning when the page/tab is closed or suspended. The local scheduler is the option for running **actual** four-agent AI workflows without Cloudflare, and it needs an always-on host.

## Test

```powershell
node paper-trading/test-browser-scanner.mjs
node automation/local/test-scheduler.mjs
```

Both tests use synthetic exchange data or mocked GitHub requests and do not spend AI tokens.
