"""Offline Azure OpenAI Responses API contract checks (legacy test filename)."""
import importlib.util
import os
import pathlib
import unittest
import io
import urllib.error
from unittest.mock import patch

path = pathlib.Path(__file__).with_name("run.py")
spec = importlib.util.spec_from_file_location("azure_openai_paper_trader", path)
trader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trader)


class AzureOpenAITests(unittest.TestCase):
    def test_foundry_responses_payload_and_headers(self):
        calls = []
        def fake_request(url, headers=None, payload=None, timeout=None):
            calls.append((url, headers, payload))
            return {"output": [{"type": "message", "content": [{"type": "output_text", "text": '{"stance":"HOLD","confidence":0.8,"reason":"No edge","question_to_team":"Wait?"}'}]}],
                    "usage": {"input_tokens": 88, "output_tokens": 24,
                              "input_tokens_details": {"cached_tokens": 12}}}
        env = {"AZURE_OPENAI_API_KEY": "unit-test-only"}
        with patch.dict(os.environ, env), patch.object(trader, "request_json", side_effect=fake_request):
            usage = {}
            output = trader.llm("Analyst", "Test rules", {"price": 100}, usage)
        self.assertEqual(output["stance"], "HOLD")
        self.assertEqual(usage["input_tokens"], 88)
        self.assertEqual(usage["cached_input_tokens"], 12)
        self.assertEqual(usage["by_agent"]["Analyst"]["input_tokens"], 88)
        self.assertEqual(usage["by_agent"]["Analyst"]["output_tokens"], 24)
        self.assertEqual(usage["by_agent"]["Analyst"]["calls"], 1)
        self.assertEqual(usage["last_cycle_by_agent"]["Analyst"]["cached_input_tokens"], 12)
        self.assertEqual(usage["cache_creation_input_tokens"], 0)
        endpoint, headers, payload = calls[0]
        self.assertEqual(endpoint, "https://rajaiagents.services.ai.azure.com/openai/v1/responses")
        self.assertEqual(headers["api-key"], "unit-test-only")
        self.assertEqual(payload["model"], "gpt-6.2-sol")
        self.assertIn("price", payload["input"])
        self.assertIn("instructions", payload)
        # Analyst is a macro researcher; the Trader, not Analyst, votes on entries.
        self.assertIn("MACRO AND NEWS ANALYST ONLY", payload["instructions"])
        self.assertIn("research_focus", payload["instructions"])
        self.assertIn("not BUY/SELL signals", payload["instructions"])
        self.assertNotIn("Prefer HOLD when uncertain", payload["instructions"])
        self.assertIn("PAPER trading workflow", payload["instructions"])
        self.assertIs(payload["store"], False)
        self.assertNotIn("temperature", payload)

    def test_each_agent_token_totals_are_attributed_separately(self):
        used = {"calls": 0}
        def fake_request(url, headers=None, payload=None, timeout=None):
            used["calls"] += 1
            n = used["calls"]
            return {"output": [{"type": "message", "content": [
                    {"type": "output_text", "text": '{"stance":"HOLD","confidence":0.8,"reason":"No edge"}'}]}],
                    "usage": {"input_tokens": 100*n, "output_tokens": 20*n}}
        with patch.dict(os.environ, {"AZURE_OPENAI_API_KEY":"unit-test-only"}), patch.object(trader, "request_json", side_effect=fake_request):
            usage = {}
            trader.llm("Analyst", "Test", {"price":1}, usage)
            trader.llm("Market Finder", "Test", {"price":1}, usage)
            trader.llm("Analyst", "Test", {"price":1}, usage)
        self.assertEqual(usage["input_tokens"], 600)
        self.assertEqual(usage["calls"], 3)
        self.assertEqual(usage["by_agent"]["Analyst"]["input_tokens"], 400)
        self.assertEqual(usage["by_agent"]["Market Finder"]["input_tokens"], 200)
        self.assertEqual(usage["last_cycle_by_agent"]["Analyst"]["input_tokens"], 300)

    def test_compact_context_preserves_all_five_timeframes(self):
        frames = {k:{"status":"ok","rsi14":46.2,"stoch_k":88,"stoch_d":80,
                      "signals":["stoch_bearish_cross"],"source":"gate_futures",
                      "candles":90,"divergences":[],"last_closed_candle":1234}
                  for k in ("2m","3m","5m","15m","30m")}
        frames["30m"]={"status":"insufficient_history"}
        compact=trader.compact_oscillator_context(frames)
        self.assertEqual(len(compact),5)
        self.assertEqual(compact["2m"]["signals"],["stoch_bearish_cross"])
        self.assertEqual(compact["30m"],{"status":"insufficient_history"})
        self.assertNotIn("source", compact["2m"])
        setups={"candidates":[{"pattern":"bearish_vwap_rejection","side":"SELL",
                "reference_level":3650.5,"invalidation_level":3655,"time":1234,
                "evidence":"long verbose repeated explanation"}],"last_closed_candle":1234,
                "utc_day_vwap":3650.5,"structure":"lower_highs_lower_lows"}
        cs=trader.compact_setup_context(setups)
        self.assertEqual(cs["candidates"][0]["invalid"],3655)
        self.assertNotIn("evidence",cs["candidates"][0])

    def test_http_400_error_exposes_code_without_leaking_secret(self):
        secret = "sensitive-secret-key-123456789"
        response = b'{"error":{"type":"invalid_request_error","message":"Invalid model deployment: sensitive-secret-key-123456789"}}'
        http_error = urllib.error.HTTPError("https://example.com", 400, "Bad Request", {}, io.BytesIO(response))
        with patch.dict(os.environ, {"AZURE_OPENAI_API_KEY": secret}):
            detail = trader.safe_provider_error(http_error)
        self.assertIn("HTTP 400", detail)
        self.assertIn("invalid_request_error", detail)
        self.assertNotIn(secret, detail)
        self.assertIn("[REDACTED]", detail)

    def test_http_error_without_body(self):
        http_error = urllib.error.HTTPError("https://example.com", 400, "Bad Request", {}, io.BytesIO(b"not-json"))
        detail = trader.safe_provider_error(http_error)
        self.assertIn("HTTP 400", detail)
        self.assertIn("unreadable", detail)

    def test_missing_key_fails_closed(self):
        env = {"AZURE_OPENAI_API_KEY": ""}
        with patch.dict(os.environ, env):
            with self.assertRaises(RuntimeError):
                trader.llm("Trader", "Rules", {})


if __name__ == "__main__":
    unittest.main()
