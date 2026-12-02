"""Feedback summaries from REAL recorded paper fills, not hypothetical candles.

Feeds recent closed outcomes and rejection diagnostics to the agents on the
next cycle; NEVER changes policy weights or claims an ML model was retrained.
"""
import math
from collections import defaultdict


def _pattern(trade):
    evidence = trade.get("entry_evidence") or {}
    return (evidence.get("pattern")
            or (evidence.get("setup") or {}).get("pattern")
            or trade.get("signal_pattern") or "unspecified")


def summarize_learning(state, limit=80):
    trades = [x for x in state.get("trades", [])[-limit:]
              if isinstance(x.get("net_after_all_fees"), (int, float))
              and math.isfinite(x["net_after_all_fees"])]
    groups = defaultdict(list)
    for t in trades:
        groups[(str(t.get("side", "UNKNOWN")), str(_pattern(t)))].append(t)
    stats = []
    for (side, pattern), cases in groups.items():
        profits = [t["net_after_all_fees"] for t in cases]
        wins = sum(p > 0 for p in profits)
        stats.append({
            "side": side, "pattern": pattern, "n": len(cases),
            "wins": wins, "losses_or_flat": len(cases)-wins,
            "realized_net_total": round(sum(profits), 4),
            "realized_net_mean": round(sum(profits)/len(profits), 4),
            "exit_reasons": sorted({str(t.get("reason", "unknown")) for t in cases}),
        })
    stats.sort(key=lambda x: (-x["n"], x["pattern"]))
    last = trades[-8:]
    return {
        "sample_type": "actual_closed_paper_trades_only",
        "closed_trade_count": len(trades),
        "recent_net_total": round(sum(x["net_after_all_fees"] for x in last), 4),
        "recent_wins": sum(x["net_after_all_fees"] > 0 for x in last),
        "recent_losses_or_flat": sum(x["net_after_all_fees"] <= 0 for x in last),
        "patterns": stats[:12],
        "warning": "Descriptive small samples only; no causal evidence or automatic parameter tuning.",
    }
