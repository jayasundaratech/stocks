"""Offline regression for independent LONG and SHORT paper positions.

No real orders. These tests protect the shared 1% risk / 5x notional book,
side-specific stops, closure and older single-position ledger compatibility.
"""
import unittest
import run as engine
from paper_probe import select_probe


class DualDirectionTests(unittest.TestCase):
    def setUp(self):
        self.s = engine.fresh_state()
        self.assertTrue(engine.enter_position(self.s, "BUY", 100, 60000,
                                               risk_fraction=0.0025))

    def test_simultaneous_opposite_sides_have_separate_slots(self):
        self.assertTrue(engine.enter_position(self.s, "SELL", 100, 120000,
                                               risk_fraction=0.0025))
        self.assertEqual(self.s["position"]["side"], "LONG")
        self.assertEqual(self.s["hedge_position"]["side"], "SHORT")
        self.assertNotEqual(self.s["position"]["stop"], self.s["hedge_position"]["stop"])
        self.assertFalse(engine.enter_position(self.s, "SELL", 100, 180000))
        self.assertFalse(engine.enter_position(self.s, "BUY", 100, 180000))
        self.assertLessEqual(engine.estimated_open_risk(self.s),
                             engine.equity(self.s, 100) * engine.RISK + 0.05)
        gross = sum(p["entry"] * p["quantity"] for _, p in engine.active_positions(self.s))
        self.assertLessEqual(gross, engine.equity(self.s, 100) * 5.0 + 0.05)

    def test_independent_stop_closure_does_not_delete_other_leg(self):
        self.assertTrue(engine.enter_position(self.s, "SELL", 100, 120000,
                                               risk_fraction=0.0025))
        self.s["last_processed_minute"] = 120000
        engine.process_stops(self.s, [{
            "time": 180000, "open": 100.0, "high": 100.25, "low": 99.6,
            "close": 99.9, "volume": 4,
        }])
        self.assertIsNone(self.s["position"])
        self.assertEqual(self.s["hedge_position"]["side"], "SHORT")
        self.assertEqual(len(self.s["trades"]), 1)
        self.assertEqual(self.s["trades"][0]["position_slot"], "position")
        self.assertEqual(self.s["trades"][0]["reason"], "stop_loss")
        self.assertAlmostEqual(engine.equity(self.s, 99.9),
                               self.s["cash"]+engine.unrealized(self.s["hedge_position"], 99.9))

    def test_both_stops_can_close_on_same_ambiguous_candle(self):
        self.assertTrue(engine.enter_position(self.s, "SELL", 100, 120000,
                                               risk_fraction=0.0025))
        self.s["last_processed_minute"] = 120000
        engine.process_stops(self.s, [{
            "time": 180000, "open": 100.0, "high": 100.4, "low": 99.6,
            "close": 100.0, "volume": 10,
        }])
        self.assertIsNone(self.s["position"])
        self.assertIsNone(self.s["hedge_position"])
        self.assertEqual({t["side"] for t in self.s["trades"]}, {"LONG", "SHORT"})
        self.assertEqual({t["position_slot"] for t in self.s["trades"]},
                         {"position", "hedge_position"})
        self.assertEqual(engine.equity(self.s, 100), self.s["cash"])

    def test_ai_close_side_cannot_guess_which_hedged_leg_to_close(self):
        self.assertEqual(engine.choose_ai_close_slot(self.s, None), "position")
        self.assertTrue(engine.enter_position(self.s, "SELL", 100, 120000,
                                               risk_fraction=0.0025))
        self.assertIsNone(engine.choose_ai_close_slot(self.s, None))
        self.assertIsNone(engine.choose_ai_close_slot(self.s, "NONE"))
        self.assertEqual(engine.choose_ai_close_slot(self.s, "SHORT"),
                         "hedge_position")
        self.assertEqual(engine.choose_ai_close_slot(self.s, "LONG"), "position")
        engine.exit_position(self.s, 100, 180000, "ai_close", slot="hedge_position")
        self.assertIsNotNone(self.s["position"])
        self.assertIsNone(self.s["hedge_position"])

    def test_remaining_book_risk_prevents_second_full_risk_leg(self):
        s = engine.fresh_state()
        self.assertTrue(engine.enter_position(s, "BUY", 100, 60000,
                                              risk_fraction=engine.RISK))
        self.assertFalse(engine.enter_position(s, "SELL", 100, 120000,
                                               risk_fraction=engine.RISK))
        self.assertEqual(len(engine.active_positions(s)), 1)

    def test_older_single_position_persisted_state_works(self):
        legacy = engine.fresh_state()
        legacy.pop("hedge_position")
        self.assertTrue(engine.enter_position(legacy, "BUY", 100, 60000,
                                              risk_fraction=0.0025))
        self.assertEqual(len(engine.active_positions(legacy)), 1)
        self.assertTrue(engine.enter_position(legacy, "SELL", 100, 120000,
                                              risk_fraction=0.0025))
        self.assertEqual(legacy["hedge_position"]["side"], "SHORT")

    def test_qualified_opposite_probe_on_fresh_closed_candle(self):
        # Two confirmations (candle, EMA, volume) are supplied by this setup.
        bars=[]
        base=120000*178
        for i in range(27):
            price=100 - .007*i
            bars.append({"time":base+i*120000,"open":price,"close":price,
                         "high":price+.25,"low":price-.25,"volume":50})
        bars[10]["low"]=97.4  # prior confirmed downside support
        bars[12]["high"]=101.0  # prior confirmed counter-side resistance
        bars[-1].update({"open":100,"close":99,"high":100.06,"low":98.94})
        setup={"last_closed_candle":bars[-1]["time"],"ema9":99.5,"ema21":99.9,
               "candidates":[{"side":"SELL","pattern":"bearish_volume_breakdown",
                              "price":99,"invalidation_level":99.4,
                              "relative_volume":1.7}]}
        venue={"provider":"gate_futures","market_type":"linear_perpetual","pair":"XAUTUSDT"}
        mark=98.9901
        now_ms=bars[-1]["time"]+120000+25000
        choice, reason=select_probe(self.s, setup, bars, mark, venue,
                                    now_ms,"2026-12-01")
        self.assertEqual(reason,"qualified_directional_paper_probe")
        self.assertEqual(choice["side"],"SELL")
        self.assertTrue(engine.open_paper_probe(
            self.s,choice,mark,bars[-1]["time"]+120000,
            "2026-12-01T01:00:00+00:00"))
        self.assertEqual(self.s["position"]["side"],"LONG")
        self.assertEqual(self.s["hedge_position"]["side"],"SHORT")
        self.assertEqual(self.s["last_paper_probe"]["position_slot"],"hedge_position")

    def test_not_auto_hedge_single_confirmation(self):
        bars=[]
        base=120000*178
        for i in range(23):
            price=100
            bars.append({"time":base+i*120000,"open":price,"close":price,
                         "high":100.25,"low":99.75,"volume":50})
        bars[-1].update({"open":100,"close":99,"high":100.1,"low":98.9})
        setup={"last_closed_candle":bars[-1]["time"],"ema9":100.2,"ema21":100.1,
               "candidates":[{"side":"SELL","pattern":"bearish_volume_breakdown",
                              "price":99,"invalidation_level":101,
                              "relative_volume":0.2}]}
        venue={"provider":"gate_futures","market_type":"linear_perpetual","pair":"XAUTUSDT"}
        choice, reason=select_probe(self.s,setup,bars,98.99,venue,
                                    bars[-1]["time"]+120000+25000,"2026-12-01")
        self.assertIsNone(choice)
        self.assertEqual(reason,"no_opposite_side_setup_confirmed")


if __name__ == "__main__":
    unittest.main()
