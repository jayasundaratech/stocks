"""Fail-closed and retryable save for the XAUT paper trading account branch.

The account and trade ledger are the durable source of truth. Only ordinary
fast-forward pushes are permitted. No force-push or automatic reset/rebase of
trading state is allowed. A remote rejection must never be reported as success.
"""
import pathlib
import subprocess
import sys
import time


def cmd(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True,
                          timeout=40, check=False)


def save_paper_branch(attempts=3, sleeper=time.sleep, command=cmd):
    def run(*args):
        response = command(*args)
        return response.returncode

    if run("config", "user.name", "github-actions[bot]") or run(
        "config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"):
        raise RuntimeError("Git identity setup failed")
    if run("add", "paper-trading/state.json", "paper-trading/memory.json"):
        raise RuntimeError("Failed to stage paper-trading account files")
    dirty = run("diff", "--cached", "--quiet")
    if dirty == 0:
        return "already_current"
    if dirty != 1:
        raise RuntimeError("Failed to inspect staged paper-state changes")
    if run("commit", "-m", "paper: update XAUTUSDT account and agent discussion"):
        raise RuntimeError("Failed to commit paper-state snapshot")

    local = command("rev-parse", "HEAD")
    if local.returncode:
        raise RuntimeError("Cannot verify local paper-state commit")
    local_sha = local.stdout.strip()
    for attempt in range(attempts):
        if run("push", "origin", "HEAD:paper-state") == 0:
            return "persisted"
        # A network failure may happen after GitHub ACCEPTED the new ref.
        remote = command("ls-remote", "origin", "refs/heads/paper-state")
        remote_sha = remote.stdout.split()[0] if remote.returncode == 0 and remote.stdout.strip() else ""
        if remote_sha == local_sha:
            return "persisted"
        # A different remote update MUST NOT be overwritten or silently rebased.
        if remote_sha and run("merge-base", "--is-ancestor", remote_sha, local_sha) != 0:
            raise RuntimeError("Remote paper-state changed concurrently; refusing unsafe state overwrite")
        if attempt + 1 < attempts:
            sleeper(3 * (attempt + 1))
    raise RuntimeError("Paper-state push rejected after bounded retries; stopping automatic chain")


if __name__ == "__main__":
    try:
        result = save_paper_branch()
        print("Paper account durable persistence:", result)
    except Exception as exc:
        # No command stdout/stderr, remote URLs, auth headers or credentials.
        print("Paper account persistence failed:", str(exc), file=sys.stderr)
        sys.exit(1)
