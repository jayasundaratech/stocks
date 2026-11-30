"""Self-chaining GitHub Actions scheduler for XAUT paper trading.

GitHub Actions native cron is best-effort and cannot run every two minutes.
After a successful paper cycle, GitHub's GITHUB_TOKEN can send a workflow_dispatch
for the NEXT cycle. This file has NO external secrets and NO model calls.
Runs are serialized by the existing GitHub workflow concurrency group.
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request

WORKFLOW = "xaut-paper-agents.yml"
ACTIVE = {"queued", "in_progress", "waiting", "pending", "requested"}
# Allow enough time for the previous minute bar to be finalized on exchange.
CANDLE_SETTLE_SECONDS = 12


def seconds_until_next_close(now=None):
    """Seconds until the NEXT even UTC minute plus a short settling delay."""
    if now is None:
        now = dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        raise ValueError("UTC-aware time required")
    current = now.timestamp()
    period = 120
    target = ((int((current - CANDLE_SETTLE_SECONDS) // period)) + 1) * period + CANDLE_SETTLE_SECONDS
    return max(0.0, target - current)


def should_queue_next(runs, current_run_id):
    """Don't add another autonomous chain when a successor is already pending.

    The currently running workflow is not a conflicting successor. When a
    different workflow run is active it will itself reach this scheduler.
    """
    for entry in runs:
        if str(entry.get("id")) == str(current_run_id):
            continue
        if entry.get("status") in ACTIVE:
            return False
    return True


def github_json(url, token, payload=None, timeout=20):
    headers = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "XAUT-Paper-Chain/1.0",
    }
    data = None
    method = "GET"
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload, separators=(",", ":")).encode()
        method = "POST"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as reply:
        body = reply.read(8 * 1024 * 1024 + 1)
        if len(body) > 8 * 1024 * 1024:
            raise RuntimeError("GitHub response exceeds safe size limit")
        return reply.status, json.loads(body) if body else None


def run(token, repository, run_id, sleep=time.sleep, api=github_json):
    if not token or not repository or not run_id:
        raise RuntimeError("Missing GITHUB_TOKEN / GITHUB_REPOSITORY / GITHUB_RUN_ID")
    endpoint = "https://api.github.com/repos/" + repository + "/actions/workflows/" + WORKFLOW
    status, result = api(endpoint + "/runs?per_page=40", token)
    if status != 200 or not isinstance(result, dict):
        raise RuntimeError("GitHub workflow status unavailable; refusing duplicate dispatch")
    if not should_queue_next(result.get("workflow_runs", []), run_id):
        return {"status": "skipped", "reason": "successor workflow is already queued/running"}

    sleep(seconds_until_next_close())
    # Check again AFTER sleeping: a manual run may have started in the meantime.
    status, result = api(endpoint + "/runs?per_page=40", token)
    if status != 200 or not isinstance(result, dict):
        raise RuntimeError("GitHub workflow status unavailable after wait")
    if not should_queue_next(result.get("workflow_runs", []), run_id):
        return {"status": "skipped", "reason": "successor started during candle wait"}

    status, _ = api(endpoint + "/dispatches", token, {
        "ref": "main",
        "inputs": {"auto_continue": "true"},
    })
    if status != 204:
        raise RuntimeError("GitHub workflow_dispatch returned HTTP " + str(status))
    return {"status": "dispatched", "reason": "next completed 2-minute candle cycle queued"}


if __name__ == "__main__":
    try:
        result = run(os.environ.get("GH_TOKEN", ""),
                     os.environ.get("GITHUB_REPOSITORY", ""),
                     os.environ.get("GITHUB_RUN_ID", ""))
        print("GitHub two-minute handoff: " + result["status"] + " — " + result["reason"])
    except urllib.error.HTTPError as exc:
        # Avoid printing authorization headers, URLs containing credentials,
        # raw API response bodies or GitHub token.
        print("GitHub two-minute handoff HTTP error " + str(exc.code), file=sys.stderr)
        raise SystemExit(1)
    except Exception as exc:
        print("GitHub two-minute handoff failed: " + str(exc), file=sys.stderr)
        raise SystemExit(1)
