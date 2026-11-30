# Independent paper-trading workflow scheduler (Cloudflare)

This is a deployable **Cloudflare Worker Cron Trigger** for the existing GitHub Actions paper trader. GitHub Actions' native `schedule` event is best-effort and can miss runs. The Worker checks GitHub runs every **two minutes** (UTC even minutes). If the latest run was started at least 90 seconds ago and none are queued/active, it sends an authenticated `workflow_dispatch` to `main`. The trading engine runs the AI once per newly completed 2m candle; skipped/redundant runs don't create new AI calls.

**Not active until deployed.** The repo contains no GitHub token. Do not put one in `wrangler.toml`, files, or chat.

## Setup

1. In GitHub `jayasundaratech/stocks`, create a **fine-grained PAT** scoped to this repository, with **Actions: Read and write** permission only. Set a sensible expiry and rotate it.
2. In this directory (`automation/cloudflare`), authenticate Wrangler to the intended Cloudflare account: `npx wrangler login`.
3. Store the PAT securely as a Cloudflare Worker secret: `npx wrangler secret put GITHUB_WORKFLOW_TOKEN` and paste it into the private interactive prompt. Do not log or echo it.
4. Deploy the Worker and its two-minute Cron Trigger: `npx wrangler deploy`. Deployment is an explicit account action and may require billable Cloudflare usage. Ensure Cron appears in Workers & Pages > Worker > Triggers.
5. Check Workers Cron invocation history and the GitHub Actions run list for `workflow_dispatch` events. Confirm updates to `paper-state`. Cron trigger changes may take up to ~15 minutes to propagate.
6. Keep `MAX_AGENT_CYCLES_PER_DAY=48` unless you deliberately budget for more requests. At one full four-agent analysis every two minutes, a full 24-hour day could require **720 analysis cycles / 2,880 model calls**. The default 48-cycle allowance covers only the first 48 eligible completed candles per UTC day, not continuous 24-hour two-minute AI analysis. Increasing the cap can substantially increase Azure model charges and GitHub Actions usage. The engine continues to check protective paper stops whenever a run occurs, even when the AI budget has been reached.  All model inference is billable, even though orders are simulated. More scheduled runs also consume GitHub Actions runner minutes.

## Safety

- The Worker does not carry the model secret `OPENAI62`. That remains in the GitHub Actions `API` environment.
- The Worker checks for existing queued/in-progress jobs and recent starts to avoid duplicate billing. The GitHub workflow itself has a serialized concurrency group and candle-level deduplication. Occasional duplicate dispatch is still possible due to network races.
- A PAT or GitHub API outage causes an error; the Worker does **not** guess that the paper trader ran.
- The Cron attempts a run every **two minutes**. Network latency, Cloudflare Cron dispatch latency, GitHub workflow startup, and model inference still mean it may **not finish within the two-minute candle**. The dashboard's live WebSocket does not itself execute backend paper trades. An always-on trading service is preferable for time-critical two-minute entry and risk execution.
- No real brokerage order APIs are used.
- Disable scheduled runs by setting `crons = []` in Wrangler and redeploying. Revoke the GitHub PAT if no longer used.

Test locally without credentials: `node test-worker.mjs`.

Sources: [Cloudflare Workers Cron Triggers](https://developers.cloudflare.com/workers/configuration/cron-triggers/), [GitHub Actions workflow dispatch REST API](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event).
