"""Integration checks: the live 100-strategy paper engine runs without paid AI.

Network-free synthetic OHLCV market data; do not confuse the virtual
test fills with live exchange prices or performance.
"""
import copy
import datetime as dt
import importlib.util
import os
import pathlib
import unittest
from unittest.mock import patch

root=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("xaut_rules_only_runner",root/"run.py")
engine=importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


# Test the EXACT single-strategy scanner used by production, not fake signals.
sys_path=str(root/"tests")
import sys
if sys_path not in sys.path:
    sys.path.insert(0,sys_path)
from test_multi_strategy import price_history

def completed_minute_history():
    two, minutes=price_history()
    stamp=dt.datetime.fromtimestamp((two[-1]["time"]+120001)/1000,dt.timezone.utc)
    provenance={"provider":"gate_futures","pair":"XAUTUSDT",
                "market_type":"linear_perpetual","price":minutes[-1]["close"]}
    return minutes,provenance,stamp


class RulesOnlyModeTests(unittest.TestCase):
    def test_default_cycle_runs_market_rules_and_no_four_agents(self):
        minutes,venue,clock=completed_minute_history()
        state=engine.fresh_state()
        state["token_usage"]={"input_tokens":15000,"output_tokens":5000,
                              "cached_input_tokens":0,"calls":27}
        state["conversations"]=[{
            "time":"2026-11-30T03:00:00+00:00",
            "agents":[{"agent":"Analyst","stance":"HOLD"}],
            "decision":"HOLD","result":"historic"}]
        original_calls=state["token_usage"]["calls"]
        captured=[]
        with patch.dict(os.environ,{"PAPER_AI_MODE":"off",
                                     "PAPER_PROGRESS_PUBLISH":"0"}), \
             patch.object(engine,"load_state",return_value=state), \
             patch.object(engine,"save",side_effect=lambda s: captured.append(copy.deepcopy(s))), \
             patch.object(engine,"get_minutes",return_value=(minutes,venue)), \
             patch.object(engine,"utcnow",return_value=clock), \
             patch.object(engine,"Memory",side_effect=AssertionError("RAG instance must not exist")), \
             patch.object(engine,"llm",side_effect=AssertionError("no LLM calls")), \
             patch.object(engine,"read_news",side_effect=AssertionError("no news fetch")), \
             patch.object(engine,"get_native_timeframe",side_effect=AssertionError("no extra cloud requests")), \
             patch.object(engine,"cached_research",side_effect=AssertionError("no AI research")), \
             patch.object(engine,"process_stops",wraps=engine.process_stops) as stops:
            engine.main()
            stops.assert_called_once()
        self.assertEqual(len(captured),1,"State still persisted every cycle")
        result=captured[0]
        self.assertEqual(result["execution_mode"],"rules_only_lab")
        self.assertEqual(result["status"],"rules_only_lab_active")
        self.assertEqual(result["agent_progress"]["stage"],"disabled_rules_only")
        self.assertEqual(result["agent_progress"]["completed"],[])
        self.assertEqual(result["agent_progress"]["decision"],"NOT_CALLED")
        self.assertEqual(result["last_cycle_ai_calls"],0)
        self.assertFalse(result["last_scanner_decision"]["agents_called"])
        self.assertEqual(result["token_usage"]["calls"],original_calls)
        self.assertEqual(len(result["strategy_catalog_scan"]["evaluations"]),1)
        self.assertEqual(result["strategy_catalog_scan"]["coverage"]["registered"],1)
        self.assertEqual(result["strategy_lab"]["version"],"vwap_ema8_21_only_v1")
        self.assertGreater(result["strategy_lab"]["total_opened"],0,
                           "Deterministic simulator should open observed signals")
        self.assertEqual(result["last_scanner_decision"]["catalog_signal_count"],
                         result["strategy_catalog_scan"]["signal_count"])
        # Historic chat remains audit data but is no longer a live agent vote.
        self.assertEqual(len(result["conversations"]),1)
        self.assertEqual(result["conversations"][0]["decision"],"HOLD")

    def test_off_is_default_when_setting_is_missing(self):
        minutes,venue,clock=completed_minute_history()
        out=[]
        with patch.dict(os.environ,{"PAPER_PROGRESS_PUBLISH":"0"},clear=True), \
             patch.object(engine,"load_state",return_value=engine.fresh_state()), \
             patch.object(engine,"save",side_effect=lambda s:out.append(copy.deepcopy(s))), \
             patch.object(engine,"get_minutes",return_value=(minutes,venue)), \
             patch.object(engine,"utcnow",return_value=clock), \
             patch.object(engine,"Memory",side_effect=AssertionError("no Memory()")), \
             patch.object(engine,"llm",side_effect=AssertionError("no AI call")):
            engine.main()
        self.assertEqual(len(out),1)
        self.assertEqual(out[0]["execution_mode"],"rules_only_lab")
        self.assertEqual(out[0]["last_cycle_ai_calls"],0)

    def test_rules_only_does_not_reenter_on_same_completed_candle(self):
        minutes,venue,clock=completed_minute_history()
        captured=[]
        s=engine.fresh_state()
        with patch.dict(os.environ,{"PAPER_AI_MODE":"off"}), \
             patch.object(engine,"load_state",side_effect=lambda:s), \
             patch.object(engine,"save",side_effect=lambda st:captured.append(copy.deepcopy(st))), \
             patch.object(engine,"get_minutes",return_value=(minutes,venue)), \
             patch.object(engine,"utcnow",return_value=clock), \
             patch.object(engine,"llm",side_effect=AssertionError("no AI call")):
            engine.main()
            opened=s["strategy_lab"]["total_opened"]
            engine.main()
        self.assertEqual(len(captured),2)
        self.assertEqual(s["strategy_lab"]["total_opened"],opened,
                         "A repeated two-minute scan must not open duplicate trials")
        self.assertEqual(s["strategy_lab"]["last_scan"]["status"],"duplicate_not_opened")


if __name__=="__main__":
    unittest.main()
