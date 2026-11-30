"""Offline contract checks for Azure Foundry Claude Messages integration."""
import importlib.util
import os
import pathlib
import unittest
import io
import urllib.error
from unittest.mock import patch

path = pathlib.Path(__file__).with_name("run.py")
spec = importlib.util.spec_from_file_location("claude_paper_trader", path)
trader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trader)


class AzureClaudeTests(unittest.TestCase):
    def test_foundry_messages_payload_and_headers(self):
        calls = []
        def fake_request(url, headers=None, payload=None, timeout=None):
            calls.append((url, headers, payload))
            return {"content": [{"type": "text", "text": '{"stance":"HOLD","confidence":0.8,"reason":"No edge","question_to_team":"Wait?"}'}],
                    "usage": {"input_tokens": 88, "output_tokens": 24,
                              "cache_read_input_tokens": 12, "cache_creation_input_tokens": 6}}
        env = {"AZURE_AI_API_KEY": "unit-test-only", "ANTHROPIC_API_KEY": "", "CLAUDE_API_KEY": ""}
        with patch.dict(os.environ, env), patch.object(trader, "request_json", side_effect=fake_request):
            usage = {}
            output = trader.llm("Analyst", "Test rules", {"price": 100}, usage)
        self.assertEqual(output["stance"], "HOLD")
        self.assertEqual(usage["input_tokens"], 88)
        self.assertEqual(usage["cached_input_tokens"], 12)
        self.assertEqual(usage["cache_creation_input_tokens"], 6)
        endpoint, headers, payload = calls[0]
        self.assertEqual(endpoint, "https://rajaiagents.services.ai.azure.com/anthropic/v1/messages")
        self.assertEqual(headers["x-api-key"], "unit-test-only")
        self.assertEqual(headers["anthropic-version"], "2023-06-01")
        self.assertEqual(payload["model"], "claude-fable-5-2")
        self.assertEqual(payload["messages"][0]["role"], "user")
        self.assertNotIn("instructions", payload)
        self.assertNotIn("temperature", payload)  # unsupported by claude-fable-5-2

    def test_http_400_error_exposes_code_without_leaking_secret(self):
        secret = "sensitive-secret-key-123456789"
        response = b'{"error":{"type":"invalid_request_error","message":"Invalid model deployment: sensitive-secret-key-123456789"}}'
        http_error = urllib.error.HTTPError("https://example.com", 400, "Bad Request", {}, io.BytesIO(response))
        with patch.dict(os.environ, {"AZURE_AI_API_KEY": secret}):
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
        env = {"AZURE_AI_API_KEY": "", "ANTHROPIC_API_KEY": "", "CLAUDE_API_KEY": ""}
        with patch.dict(os.environ, env):
            with self.assertRaises(RuntimeError):
                trader.llm("Trader", "Rules", {})


if __name__ == "__main__":
    unittest.main()
