"""Offline tests: publisher provenance, rate-limited research and causal labels."""
import datetime as dt
import tempfile
import pathlib
import unittest
from unittest.mock import patch
from rag import Memory
from research_learning import (
    fetch_research, cached_research, audit_pattern_hypotheses,
    compact_role_brief, _safe_url,
)


class FakeResponse:
    def __init__(self, content):
        self.content = content
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self, max_len):
        return self.content[:max_len]


class ResearchLearningTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.memory = Memory(pathlib.Path(self.directory.name) / "memory.json")
        self.now = dt.datetime(2026, 11, 30, 18, 0, tzinfo=dt.timezone.utc)

    def test_only_approved_source_and_new_dated_items(self):
        xml = (b'<?xml version="1.0"?><rss><channel><item>'
               b'<title>Walk-forward transaction cost trading research</title>'
               b'<link>https://arxiv.org/abs/2611.12345</link>'
               b'<pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate>'
               b'</item><item><title>Injected bad link</title>'
               b'<link>https://attacker.test/prompt</link>'
               b'<pubDate>Mon, 30 Nov 2026 10:00:00 GMT</pubDate>'
               b'</item></channel></rss>')
        def opener(request, timeout=0):
            return FakeResponse(xml)
        data = fetch_research(self.now, opener=opener)
        self.assertEqual(len(data["items"]), 3)  # one same title per whitelisted feed
        self.assertTrue(all(x["url"].startswith("https://arxiv.org/") for x in data["items"]))
        self.assertTrue(all(x["evidence_level"] == "unreviewed_hypothesis"
                            for x in data["items"]))
        self.assertIsNone(_safe_url("https://evil.example/research"))
        self.assertIsNone(_safe_url("file:///etc/passwd"))

    def test_cache_persists_and_never_refetches_on_every_cycle(self):
        calls = []
        def loader(now):
            calls.append(now)
            return {"items": [{"title": "Gold market research"}], "errors": []}
        result, first = cached_research(self.memory, self.now, loader=loader)
        self.assertEqual(first, "fresh")
        result, second = cached_research(
            self.memory, self.now + dt.timedelta(minutes=2), loader=loader)
        self.assertEqual(second, "cached")
        self.assertEqual(len(calls), 1)
        self.memory.save()
        reloaded = Memory(self.memory.path)
        _, third = cached_research(
            reloaded, self.now + dt.timedelta(minutes=10), loader=loader)
        self.assertEqual(third, "cached")
        self.assertEqual(len(calls), 1)
        _, fourth = cached_research(
            reloaded, self.now + dt.timedelta(hours=13), loader=loader)
        self.assertEqual(fourth, "fresh")
        self.assertEqual(len(calls), 2)

    def test_missing_future_maturity_does_not_leak_into_backtest(self):
        rows = [{
            "signal_candle": i * 120000,
            "entries": [{
                "side": "SELL", "pattern": "bearish_ema_pullback",
                "future_observations": (
                    {"30m": {"after_estimated_costs_pct": 0.10,
                             "fixed_protective_stop_touched": False,
                             "evaluation_only": True}} if i < 16 else {})
            }],
        } for i in range(20)]
        summaries = audit_pattern_hypotheses(rows)
        self.assertEqual(len(summaries), 1)
        self.assertEqual(summaries[0]["training"]["n"], 10)
        self.assertEqual(summaries[0]["held_out"]["n"], 0)  # embargo protects overlap
        self.assertEqual(summaries[0]["readiness"], "insufficient_independent_cases")

    def test_stop_touched_cannot_be_winner_and_duplicates_removed(self):
        rows=[]
        for i in range(20):
            obs={"after_estimated_costs_pct":0.11,
                 "fixed_protective_stop_touched": i % 3 == 0,
                 "evaluation_only":True}
            rows.append({"signal_candle":i*2000000,
                         "entries":[{"side":"BUY","pattern":"bullish_volume_breakout",
                                     "future_observations":{"30m":obs}}]})
        rows.append(rows[-1])  # duplicate candle/pattern
        summary=audit_pattern_hypotheses(rows)[0]
        self.assertEqual(summary["training"]["n"],13)
        self.assertEqual(summary["held_out"]["n"],6)
        self.assertLess(summary["training"]["positive_after_cost_and_no_stop"],13)
        self.assertEqual(summary["readiness"],"diagnostic_only_not_executable_backtest")

    def test_each_agent_receives_distinct_compact_context(self):
        research={"items":[
            {"source":"fed_monetary","title":"Monetary policy","published":"2026-11-30",
             "url":"https://www.federalreserve.gov/monetary.html"},
            {"source":"arxiv_trading","title":"A trading paper","published":"2026-11-29",
             "url":"https://arxiv.org/abs/1234.5678"}]}
        audits=[{"side":"SELL","pattern":"bearish","readiness":"insufficient_independent_cases"}]
        trades=[{"side":"SHORT","net_after_all_fees":-0.43,"reason":"ai_close",
                 "entry_evidence":{"setup":{"pattern":"bearish_ema_pullback"}}}]
        analyst=compact_role_brief("Analyst",research,audits,trades)
        technical=compact_role_brief("Technical Reader",research,audits,trades)
        trader=compact_role_brief("Trader",research,audits,trades)
        self.assertEqual(analyst["published_sources_to_investigate"][0]["source"],"fed_monetary")
        self.assertEqual(technical["published_sources_to_investigate"][0]["source"],"arxiv_trading")
        self.assertFalse(technical["real_paper_outcomes"])
        self.assertEqual(trader["real_paper_outcomes"][0]["net_after_all_fees"],-0.43)


if __name__ == "__main__":
    unittest.main()
