"""Regression tests for distinct XAUT agent responsibility contracts.
Run: python -m unittest discover -s paper-trading/tests -p 'test_role_contract.py'
No exchange, AI or other network calls are made.
"""
import ast
import json
import os
import re
import unittest
from pathlib import Path
from unittest.mock import patch

PAPER_DIR = Path(__file__).resolve().parents[1]


def invoke_role(role, model_reply):
    """Compile only llm() from source and substitute an in-memory AI response."""
    source = (PAPER_DIR / "run.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(node for node in tree.body
                    if isinstance(node, ast.FunctionDef) and node.name == "llm")
    # Only compile llm; other trading code is not loaded or executed.
    module = ast.Module(body=[function], type_ignores=[])
    response = {"output": [{"content": [{"type": "output_text",
                                         "text": json.dumps(model_reply)}]}]}
    namespace = {
        "os": os, "json": json, "re": re,
        "MODEL": "test", "OPENAI_ENDPOINT": "https://example.invalid/test",
        "request_json": lambda *args, **kwargs: response,
    }
    exec(compile(module, str(PAPER_DIR / "run.py"), "exec"), namespace)
    with patch.dict(os.environ, {"AZURE_OPENAI_API_KEY": "test-key"}):
        return namespace["llm"](role, "", {"symbol": "XAUTUSDT"})


class AgentRoleContractTests(unittest.TestCase):
    def test_macro_analyst_never_votes_to_execute(self):
        result = invoke_role("Analyst", {
            "stance": "SELL", "macro_bias": "BEARISH",
            "trend_direction": "BEARISH", "confidence": 0.8,
            "reason": "Dated USD and yields report"}
        )
        self.assertEqual(result["stance"], "HOLD")
        self.assertEqual(result["macro_bias"], "BEARISH")
        self.assertEqual(result["trend_direction"], "UNKNOWN")
        self.assertEqual(result["opportunity_side"], "NONE")

    def test_market_finder_reports_opportunity_not_order(self):
        result = invoke_role("Market Finder", {
            "stance": "BUY", "confidence": 0.7, "reason": "Support reclaim"}
        )
        self.assertEqual(result["opportunity_side"], "LONG")
        self.assertEqual(result["macro_bias"], "UNKNOWN")

    def test_reader_reports_validation(self):
        result = invoke_role("Technical Reader", {
            "stance": "SELL", "confidence": 0.65, "reason": "Confirmed breakdown"}
        )
        self.assertEqual(result["validation_result"], "CONFIRMED")
        result2 = invoke_role("Technical Reader", {
            "stance": "HOLD", "validation_result": "REJECTED",
            "reason": "Volume too low"}
        )
        self.assertEqual(result2["validation_result"], "REJECTED")

    def test_trader_keeps_exclusive_ai_decision(self):
        result = invoke_role("Trader", {
            "stance": "CLOSE", "close_side": "LONG",
            "confidence": 0.8, "reason": "Reversal evidence"}
        )
        self.assertEqual(result["stance"], "CLOSE")
        self.assertEqual(result["close_side"], "LONG")

    def test_dashboard_uses_role_specific_labels(self):
        ui = (PAPER_DIR / "agents-panel.js").read_text(encoding="utf-8")
        self.assertIn("Macro outlook:", ui)
        self.assertIn("Market opportunity:", ui)
        self.assertIn("Technical validation:", ui)
        self.assertIn("Trader decision:", ui)
        self.assertNotIn("Agent votes: ", ui)


if __name__ == "__main__":
    unittest.main()
