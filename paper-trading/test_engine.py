"""Pure offline checks for simulator aggregation, notional cap and stop priority."""
import importlib.util
import pathlib
import unittest

path = pathlib.Path(__file__).with_name("run.py")
spec = importlib.util.spec_from_file_location("paper_trader", path)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class EngineTests(unittest.TestCase):
    def test_agent_progress_tracks_real_completion_and_does_not_fake_votes(self):
        import os
        from unittest.mock import patch
        state = p.fresh_state()
        state["last_run"] = "2026-11-30T07:00:00+00:00"
        with patch.dict(os.environ, {"PAPER_PROGRESS_PUBLISH": "0"}):
            p.publish_agent_progress(state, "analyst_running")
            self.assertEqual(state["agent_progress"]["completed"], [])
            p.publish_agent_progress(state, "market_finder_running", [
                {"agent":"Analyst","stance":"HOLD","confidence":0.81,
                 "reason":"Market evidence incomplete"}])
            self.assertEqual(len(state["agent_progress"]["completed"]), 1)
            self.assertEqual(state["agent_progress"]["completed"][0]["agent"], "Analyst")
            self.assertEqual(state["agent_progress"]["stage"], "market_finder_running")
            self.assertEqual(state["agent_progress"]["decision"], None)
            p.publish_agent_progress(state, "completed", [
                {"agent":"Trader","stance":"HOLD","confidence":0.92,
                 "reason":"No entry confirmation"}], "HOLD")
            self.assertEqual(state["agent_progress"]["decision"], "HOLD")
            self.assertEqual(state["agent_progress"]["stage"], "completed")

    def test_incomplete_cycle_never_publishes_false_completed_state(self):
        import os
        from unittest.mock import patch
        s=p.fresh_state()
        messages=[{"agent":"Trader","stance":"HOLD","confidence":0.83,
                   "reason":"No edge"}]
        with patch.dict(os.environ, {"PAPER_PROGRESS_PUBLISH":"1"}), \
             patch.object(p,"save",side_effect=AssertionError("should not save completed progress")), \
             patch.object(p.subprocess,"run",side_effect=AssertionError("should not push completed progress")):
            p.publish_agent_progress(s,"completed",messages,"HOLD")
            self.assertEqual(s["agent_progress"]["stage"],"completed")

    def test_paid_model_retry_circuit_breaker(self):
        import datetime as dt
        now=dt.datetime(2026,11,30,17,0,tzinfo=dt.timezone.utc)
        state={"consecutive_ai_errors":3,
               "last_ai_error_at":(now-dt.timedelta(minutes=10)).isoformat()}
        self.assertEqual(p.ai_cooldown_remaining(state,now),1200)
        state["consecutive_ai_errors"]=2
        self.assertEqual(p.ai_cooldown_remaining(state,now),0)
        state["consecutive_ai_errors"]=3
        self.assertEqual(p.ai_cooldown_remaining(state,now+dt.timedelta(minutes=31)),0)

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

    def test_profit_review_does_not_auto_close_long(self):
        state = p.fresh_state()
        self.assertTrue(p.enter_position(state, "BUY", 100, 60000))
        state["last_processed_minute"] = 60000
        # A strong upward candle crosses +0.60%, but must not close at it.
        p.process_stops(state, [{"time":120000, "open":100.05,
            "high":101.4, "low":100.0, "close":101.1, "volume":10}])
        pos=state["position"]
        self.assertIsNotNone(pos)
        self.assertTrue(pos["trailing_active"])
        self.assertGreater(pos["stop"], 100)
        self.assertEqual(len(state["trades"]), 0)

    def test_long_winner_runs_past_review_level(self):
        state = p.fresh_state()
        p.enter_position(state, "BUY", 100, 60000)
        state["last_processed_minute"] = 60000
        p.process_stops(state, [{"time":120000,"open":100.1,"high":100.8,
                                 "low":100.0,"close":100.7,"volume":5}])
        first_stop=state["position"]["stop"]
        p.process_stops(state, [{"time":180000,"open":100.75,"high":101.5,
                                 "low":100.7,"close":101.4,"volume":5}])
        self.assertIsNotNone(state["position"])
        self.assertGreaterEqual(state["position"]["stop"],first_stop)
        self.assertEqual(len(state["trades"]),0)

    def test_trailing_stop_protects_profit_after_future_pullback(self):
        state = p.fresh_state()
        p.enter_position(state, "BUY", 100, 60000)
        state["last_processed_minute"] = 60000
        p.process_stops(state,[{"time":120000,"open":100.1,"high":101.2,
                                 "low":100,"close":101.0,"volume":10}])
        stop=state["position"]["stop"]
        p.process_stops(state,[{"time":180000,"open":101.0,"high":101.05,
                                 "low":stop-0.1,"close":stop-0.05,"volume":6}])
        self.assertIsNone(state["position"])
        self.assertEqual(state["trades"][-1]["reason"],"trailing_stop")

    def test_short_profit_threshold_does_not_close(self):
        state=p.fresh_state()
        p.enter_position(state,"SELL",100,60000)
        state["last_processed_minute"]=60000
        p.process_stops(state,[{"time":120000,"open":99.96,"high":100.0,
                                "low":99.1,"close":99.25,"volume":4}])
        self.assertIsNotNone(state["position"])
        self.assertTrue(state["position"]["trailing_active"])
        self.assertLess(state["position"]["stop"],100)
        self.assertEqual(len(state["trades"]),0)

    def test_short_trailing_stop_exit(self):
        state=p.fresh_state()
        p.enter_position(state,"SELL",100,60000)
        state["last_processed_minute"]=60000
        p.process_stops(state,[{"time":120000,"open":99.95,"high":100,
                                "low":99.1,"close":99.2,"volume":4}])
        stop=state["position"]["stop"]
        p.process_stops(state,[{"time":180000,"open":stop+0.1,"high":stop+0.2,
                                "low":stop,"close":stop+0.2,"volume":4}])
        self.assertIsNone(state["position"])
        self.assertEqual(state["trades"][-1]["reason"],"trailing_stop")

    def test_legacy_position_target_is_informational(self):
        state=p.fresh_state()
        p.enter_position(state,"BUY",100,60000)
        state["position"]["target"]=100.6
        state["position"].pop("profit_review_price")
        state["last_processed_minute"]=60000
        p.process_stops(state,[{"time":120000,"open":100.0,"high":100.9,
                                 "low":100,"close":100.8,"volume":2}])
        self.assertIsNotNone(state["position"])
        self.assertTrue(state["position"]["trailing_active"])

    def test_stop_gap_uses_worse_open_price(self):
        state=p.fresh_state()
        p.enter_position(state,"BUY",100,60000)
        state["last_processed_minute"]=60000
        p.process_stops(state,[{"time":120000,"open":98,"high":99,
                                 "low":97.9,"close":98.5,"volume":3}])
        self.assertLess(state["trades"][-1]["exit"],99)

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


    def test_short_early_profit_trail_preserves_after_fee_gain_on_later_pullback(self):
        state = p.fresh_state()
        p.enter_position(state, "SELL", 100, 60000)
        state["last_processed_minute"] = 60000
        p.process_stops(state, [{"time": 120000, "open": 99.98,
                                 "high": 100.0, "low": 99.55,
                                 "close": 99.62, "volume": 5}])
        pos = state["position"]
        self.assertTrue(pos["trailing_active"])
        self.assertIn("early_trail_activated_at", pos)
        self.assertNotIn("profit_review_at", pos)
        stop = pos["stop"]
        self.assertLess(stop, pos["entry"])
        # A later candle may hit the ratcheted stop; we do not backdate
        # a trailing exit to the candle that first produced the low.
        p.process_stops(state, [{"time": 180000, "open": stop - 0.02,
                                 "high": stop + 0.02, "low": stop - 0.15,
                                 "close": stop, "volume": 5}])
        self.assertIsNone(state["position"])
        trade = state["trades"][-1]
        self.assertEqual(trade["reason"], "trailing_stop")
        self.assertGreater(trade["net_after_all_fees"], 0)
        self.assertGreater(trade["max_favorable_excursion_pct"], 0.32)
        self.assertGreater(trade["giveback_from_best_pct"], 0)

    def test_long_early_profit_trail_and_subthreshold_inactive(self):
        state = p.fresh_state()
        p.enter_position(state, "BUY", 100, 60000)
        state["last_processed_minute"] = 60000
        p.process_stops(state, [{"time": 120000, "open": 100.03,
                                 "high": 100.23, "low": 100.0,
                                 "close": 100.2, "volume": 3}])
        self.assertFalse(state["position"]["trailing_active"])
        p.process_stops(state, [{"time": 180000, "open": 100.2,
                                 "high": 100.50, "low": 100.15,
                                 "close": 100.42, "volume": 4}])
        pos = state["position"]
        self.assertTrue(pos["trailing_active"])
        self.assertNotIn("profit_review_at", pos)
        stop = pos["stop"]
        self.assertGreater(stop, pos["entry"])
        p.process_stops(state, [{"time": 240000, "open": stop + 0.01,
                                 "high": stop + 0.07, "low": stop - 0.04,
                                 "close": stop - 0.02, "volume": 4}])
        self.assertEqual(state["trades"][-1]["reason"], "trailing_stop")
        self.assertGreater(state["trades"][-1]["net_after_all_fees"], 0)



    def test_open_position_matching_structured_venue_allows_management(self):
        venue={"provider":"gate_futures","market_type":"linear_perpetual",
               "pair":"XAUTUSDT","checked_at":1700000000}
        position={"side":"SHORT","market_source":dict(venue)}
        p.validate_open_position_market(position, {
            **venue,"checked_at":1700000120,
            "price":3630.0,"price_cross_checked":True})
        p.validate_open_position_market({"market_source":"gate_futures"},venue)
        p.validate_open_position_market({"side":"SHORT"},venue)

    def test_open_position_rejects_changed_or_malformed_venue(self):
        venue={"provider":"gate_futures","market_type":"linear_perpetual",
               "pair":"XAUTUSDT"}
        for bad in (
            {"provider":"binance","market_type":"linear_perpetual","pair":"XAUTUSDT"},
            {"provider":"gate_futures","market_type":"spot_proxy","pair":"XAUTUSDT"},
            {"provider":"gate_futures","market_type":"linear_perpetual","pair":"BTCUSDT"},
            {"market_type":"linear_perpetual","pair":"XAUTUSDT"},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(RuntimeError):
                    p.validate_open_position_market({"market_source":bad},venue)
        with self.assertRaises(RuntimeError):
            p.validate_open_position_market({"market_source":"bybit"},venue)
        with self.assertRaises(RuntimeError):
            p.validate_open_position_market({"market_source":["gate_futures"]},venue)


if __name__ == "__main__":
    unittest.main()
