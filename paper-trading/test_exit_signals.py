"""Offline, causal tests for confirmed divergence exits and stale-pivot rejection."""
import copy
import unittest

from exit_signals import confirmed_reversal_exit


class ExitSignalTests(unittest.TestCase):
    def scenario(self, side):
        short = side == "SHORT"
        now = 120000 * 100
        bars = [
            {"time": now - 240000, "open": 99.8 if short else 100.2,
             "close": 99.7 if short else 100.3},
            {"time": now - 120000, "open": 99.7 if short else 100.3,
             "close": 99.55 if short else 100.45},
            {"time": now, "open": 99.55 if short else 100.45,
             "close": 99.65 if short else 100.35},
        ]
        direction = "bullish" if short else "bearish"
        f2 = {
            "status": "ok", "last_closed_candle": now,
            "divergences": [{
                "type": direction + "_rsi_divergence",
                "pivot_times": [now - 9 * 120000, now - 3 * 120000],
                "price_a": 99, "price_b": 98.8,
                "rsi_a": 35, "rsi_b": 42,
            }],
            "rsi14": 43 if short else 57,
            "rsi_previous": 40 if short else 60,
            "stoch_k": 31 if short else 69,
            "stoch_k_previous": 20 if short else 80,
            "stoch_d": 25 if short else 75,
            "stoch_d_previous": 27 if short else 73,
            "signals": [],
        }
        return {"side": side, "entry": 100}, {"2m": f2}, bars, (99.65 if short else 100.35)

    def test_symmetric_short_and_long_divergence_exits(self):
        for side in ("SHORT", "LONG"):
            with self.subTest(side=side):
                p, frames, bars, mark = self.scenario(side)
                decision, reason = confirmed_reversal_exit(p, frames, bars, mark)
                self.assertEqual(reason, "confirmed_countertrend_divergence_exit")
                self.assertTrue(decision["exit"])
                self.assertGreater(decision["estimated_net_price_pct"], 0)
                self.assertEqual(decision["confirmed_divergences"][0]["timeframe"], "2m")

    def test_stale_divergence_does_not_close(self):
        p, frames, bars, mark = self.scenario("SHORT")
        frames["2m"]["divergences"][0]["pivot_times"][1] = bars[-1]["time"] - 9 * 120000
        decision, reason = confirmed_reversal_exit(p, frames, bars, mark)
        self.assertIsNone(decision)
        self.assertEqual(reason, "no_recent_confirmed_countertrend_divergence")

    def test_pivot_without_two_closed_confirmation_bars_is_rejected(self):
        p, frames, bars, mark = self.scenario("LONG")
        frames["2m"]["divergences"][0]["pivot_times"][1] = bars[-1]["time"] - 120000
        decision, reason = confirmed_reversal_exit(p, frames, bars, mark)
        self.assertIsNone(decision)
        self.assertEqual(reason, "no_recent_confirmed_countertrend_divergence")

    def test_no_price_reversal_does_not_close(self):
        p, frames, bars, mark = self.scenario("SHORT")
        bars[-1]["close"] = 99.4
        decision, reason = confirmed_reversal_exit(p, frames, bars, mark)
        self.assertIsNone(decision)
        self.assertEqual(reason, "no_closed_two_minute_countertrend_confirmation")

    def test_divergence_without_oscillator_confirmation_does_not_close(self):
        p, frames, bars, mark = self.scenario("SHORT")
        f = frames["2m"]
        f["rsi14"], f["rsi_previous"] = 40, 42
        f["stoch_k"], f["stoch_k_previous"] = 20, 30
        decision, reason = confirmed_reversal_exit(p, frames, bars, mark)
        self.assertIsNone(decision)
        self.assertEqual(reason, "no_countertrend_rsi_stoch_momentum_confirmation")

    def test_unprofitable_close_not_forced_by_divergence_alone(self):
        p, frames, bars, _ = self.scenario("SHORT")
        decision, reason = confirmed_reversal_exit(p, frames, bars, 99.96)
        self.assertIsNone(decision)
        self.assertEqual(reason, "countertrend_warning_but_no_estimated_net_profit")


if __name__ == "__main__":
    unittest.main()
