"""Offline regression tests: no API calls, credentials, or exchange orders."""
import datetime as dt
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agent_learning import summarize_learning
from agentic_entry import validate_agent_entry
from agentic_research import research_for_focus
from entry_gate import IDLE_REVIEW_MINUTES


class MemoryStub:
    def __init__(self):
        self.data = {}


def candles():
    # 40 chronologically closed, intentionally increasing two-minute bars.
    out = []
    for i in range(40):
        base = 100 + i * .03
        out.append({
            "time": 1796100000000 + 120000 * i,
            "open": base, "close": base + .02,
            "high": base + .06, "low": base - .04,
            "volume": 100 + i,
        })
    return out


class AgentAutonomyTests(unittest.TestCase):
    def test_inactive_agent_research_does_not_fetch(self):
        result = research_for_focus(MemoryStub(), "SUSPICIOUS_URL",
                                    loader=lambda *a, **k: self.fail("unexpected network"))
        self.assertEqual(result["status"], "not_requested")

    def test_agent_selects_and_caches_its_research(self):
        memory = MemoryStub()
        now = dt.datetime(2026, 12, 2, tzinfo=dt.timezone.utc)
        calls = []
        def fake_loader(topic, now=None):
            calls.append(topic)
            return [{"topic": topic, "title": "Dated economic headline",
                     "published": now.isoformat(), "url": "https://news.google.com/"}]
        a = research_for_focus(memory, "USD_YIELDS", now=now, loader=fake_loader)
        b = research_for_focus(memory, "USD_YIELDS",
                               now=now + dt.timedelta(minutes=5), loader=fake_loader)
        self.assertEqual(calls, ["USD_YIELDS"])
        self.assertEqual(a["status"], "fetched")
        self.assertEqual(b["status"], "cached")

    def test_learning_counts_only_recorded_closed_trades(self):
        state = {"trades": [
            {"side": "SHORT", "entry_evidence": {"pattern": "decline"},
             "net_after_all_fees": 2.5, "reason": "trailing_stop"},
            {"side": "SHORT", "entry_evidence": {"setup": {"pattern": "decline"}},
             "net_after_all_fees": -1.5, "reason": "stop_loss"},
            {"side": "LONG", "entry_evidence": {}, "reason": "still_open"},
        ]}
        out = summarize_learning(state)
        self.assertEqual(out["closed_trade_count"], 2)
        self.assertEqual(out["recent_wins"], 1)
        self.assertEqual(out["patterns"][0]["n"], 2)
        self.assertEqual(out["patterns"][0]["realized_net_total"], 1.0)

    def test_proactive_scouting_reviews_without_scan_pattern(self):
        self.assertLessEqual(IDLE_REVIEW_MINUTES, 15)

    def test_no_agent_entry_without_three_independent_findings(self):
        bars = candles()
        mark = bars[-1]["close"]
        source = {"pair": "XAUTUSDT", "market_type": "linear_perpetual"}
        now_ms = bars[-1]["time"] + 120000 + 5000
        finder = {"opportunity_side": "LONG", "setup_proposal": {
            "side": "BUY", "family": "CONTINUATION",
            "reference_level": mark, "invalidation_level": mark - .1}}
        technician = {"validation_result": "REJECTED", "stance": "HOLD"}
        trader = {"stance": "BUY"}
        result, reason = validate_agent_entry(finder, technician, trader,
                                               bars, mark, source, now_ms)
        self.assertIsNone(result)
        self.assertEqual(reason, "technical_reader_not_confirming_entry")

    def test_ai_setup_uses_independent_planner_even_without_scanner(self):
        bars = candles()
        mark = bars[-1]["close"]
        source = {"pair": "XAUTUSDT", "market_type": "linear_perpetual"}
        now_ms = bars[-1]["time"] + 120000 + 5000
        finder = {"opportunity_side": "LONG", "setup_proposal": {
            "side": "BUY", "family": "CONTINUATION",
            "reference_level": mark, "invalidation_level": mark - .1}}
        technician = {"validation_result": "CONFIRMED", "stance": "BUY"}
        trader = {"stance": "BUY"}
        with patch("agentic_entry.plan_structural_entry") as planner:
            planner.return_value = (
                {"initial_stop": round(mark-.3, 6), "source_structure": {}},
                "causal_structural_entry_verified")
            result, reason = validate_agent_entry(finder, technician, trader,
                                                   bars, mark, source, now_ms)
        self.assertEqual(reason, "ai_discovered_setup_validated")
        self.assertEqual(result["side"], "BUY")
        self.assertTrue(planner.called)

    def test_outdated_unclosed_candle_is_not_an_entry(self):
        bars = candles()
        mark = bars[-1]["close"]
        finder = {"opportunity_side": "LONG", "setup_proposal": {"side": "BUY",
                  "family": "CONTINUATION", "reference_level": mark,
                  "invalidation_level": mark-.1}}
        reader = {"validation_result": "CONFIRMED", "stance": "BUY"}
        candidate, reason = validate_agent_entry(finder, reader, {"stance": "BUY"},
                                                  bars, mark,
                                                  {"market_type": "linear_perpetual",
                                                   "pair": "XAUTUSDT"},
                                                  bars[-1]["time"]+119000)
        self.assertIsNone(candidate)
        self.assertEqual(reason, "stale_or_unclosed_ai_signal")

    def test_run_has_provenance_and_risk_limits(self):
        source = (ROOT / "run.py").read_text(encoding="utf-8")
        self.assertIn("validate_agent_entry(", source)
        self.assertIn("research_for_focus(", source)
        self.assertIn("estimated_open_risk(", source)
        self.assertIn("loss_lock(", source)
        self.assertIn('"origin"] = (', source)


if __name__ == "__main__":
    unittest.main()
