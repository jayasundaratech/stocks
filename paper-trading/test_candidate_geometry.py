"""Regression tests for agent-facing entry and invalidation geometry."""
import unittest
from run import compact_setup_context


class CandidateGeometryTests(unittest.TestCase):
    def test_buy_invalidation_below_entry(self):
        setup = {"candidates": [{
            "pattern": "bullish_ema_pullback", "side": "BUY",
            "price": 3628.71, "reference_level": 3625.67,
            "invalidation_level": 3626.34, "relative_volume": 1.664,
            "time": 1796058720000,
        }]}
        item = compact_setup_context(setup)["candidates"][0]
        self.assertTrue(item["invalidation_correct_side"])
        self.assertEqual(item["entry"], 3628.71)
        self.assertEqual(item["volume_ratio"], 1.664)

    def test_sell_invalidation_above_entry(self):
        setup = {"candidates": [{
            "pattern": "bearish_ema_pullback", "side": "SELL",
            "price": 3620.86, "reference_level": 3622.5,
            "invalidation_level": 3625.0,
        }]}
        self.assertTrue(compact_setup_context(setup)["candidates"][0]["invalidation_correct_side"])

    def test_missing_price_does_not_crash(self):
        setup = {"candidates": [{
            "pattern": "historical_sell", "side": "SELL",
            "invalidation_level": 3640.0,
        }]}
        item = compact_setup_context(setup)["candidates"][0]
        self.assertFalse(item["invalidation_correct_side"])

    def test_reject_reversed_invalidation(self):
        setup = {"candidates": [{
            "pattern": "bad", "side": "BUY", "price": 3620.86,
            "invalidation_level": 3625.0,
        }]}
        self.assertFalse(compact_setup_context(setup)["candidates"][0]["invalidation_correct_side"])


if __name__ == "__main__":
    unittest.main()
