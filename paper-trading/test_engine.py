"""Pure offline checks for simulator aggregation, notional cap and stop priority."""
import importlib.util
import pathlib
import unittest

path = pathlib.Path(__file__).with_name("run.py")
spec = importlib.util.spec_from_file_location("paper_trader", path)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class EngineTests(unittest.TestCase):
    def test_two_minute_complete_only(self):
        start = 120000 * 100
        candles = [
            {"time": start, "open": 100, "high": 103, "low": 99, "close": 101, "volume": 2},
            {"time": start + 60000, "open": 101, "high": 104, "low": 100, "close": 102, "volume": 3},
            {"time": start + 120000, "open": 102, "high": 102, "low": 100, "close": 101, "volume": 5},
        ]
        out = p.make_two_minute(candles)
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["open"], 100)
        self.assertEqual(out[0]["high"], 104)
        self.assertEqual(out[0]["low"], 99)
        self.assertEqual(out[0]["close"], 102)
        self.assertEqual(out[0]["volume"], 5)

    def test_leverage_and_entry_fee(self):
        state = p.fresh_state()
        ok = p.enter_position(state, "BUY", 100, 123)
        self.assertTrue(ok)
        self.assertLessEqual(state["position"]["quantity"] * state["position"]["entry"], 5000.01)
        self.assertLess(state["cash"], 1000)
        self.assertEqual(state["position"]["side"], "LONG")

    def test_stop_wins_ambiguous_bar(self):
        state = p.fresh_state()
        p.enter_position(state, "BUY", 100, 60000)
        state["last_processed_minute"] = 60000
        p.process_stops(state, [{"time": 120000, "open": 100, "high": 110,
                                "low": 90, "close": 100, "volume": 1}])
        self.assertIsNone(state["position"])
        self.assertEqual(state["trades"][-1]["reason"], "stop_loss")

    def test_daily_loss_halt(self):
        state = p.fresh_state()
        state["day_start_equity"] = 1000
        state["cash"] = 969
        self.assertTrue(p.loss_lock(state, 100))

    def test_no_double_processing(self):
        state = p.fresh_state()
        state["last_processed_minute"] = 120000
        p.enter_position(state, "BUY", 100, 120000)
        p.process_stops(state, [{"time": 120000, "open": 100, "high": 101,
                                "low": 80, "close": 90, "volume": 1}])
        self.assertIsNotNone(state["position"])


if __name__ == "__main__":
    unittest.main()
