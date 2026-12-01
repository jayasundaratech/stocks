"""Regression of the Dec 1 XAUT short reversal and symmetric LONG protection.

We model stop changes only after a CLOSED 1m bar. No intrabar replay,
unrealistic stop fills, hindsight exits, or modification of existing legs.
"""
import math
import unittest
from run import (fresh_state, enter_position, process_stops, estimated_close_net,
                 stop_for_target_net, equity, RISK, estimated_open_risk,
                 PROFIT_GUARD_VERSION)


class FeeAwareProfitGuardTests(unittest.TestCase):
    def screenshot_position(self, enabled=True):
        s=fresh_state()
        pos={"side":"SHORT","entry":3633.783098,"quantity":0.1614035,
             "stop":3645.41353,"initial_stop":3645.41353,
             "entry_fee":0.234602,"opened_at":60000,
             "best_price":3633.783098,"trailing_active":False}
        if enabled:
            pos["profit_guard_version"]=PROFIT_GUARD_VERSION
        s["position"]=pos
        s["last_processed_minute"]=60000
        return s

    def test_exact_screenshot_after_cost_pnl_and_stop_inverse(self):
        s=self.screenshot_position()
        p=s["position"]
        self.assertAlmostEqual(estimated_close_net(p,3625.46),.757631175,places=6)
        self.assertAlmostEqual(estimated_close_net(p,3639.21),-1.46,delta=.02)
        for target in (0,0.10,.25,.505,1):
            mark=stop_for_target_net(p,target)
            self.assertAlmostEqual(estimated_close_net(p,mark),target,places=8)
        self.assertAlmostEqual(estimated_close_net(p,3611.980399412),2.934591456,places=6)

    def test_screenshot_short_peak_arms_protection_below_old_threshold(self):
        s=self.screenshot_position()
        p=s["position"]
        bar={"time":120000,"open":3633,"high":3634,"low":3623.9,
             "close":3625.46,"volume":5}
        process_stops(s,[bar])
        self.assertIs(s["position"],p)
        self.assertTrue(p["trailing_active"])
        self.assertEqual(p["profit_guard_activated_at"],120000)
        self.assertAlmostEqual(p["best_price"],3623.9)
        self.assertLess(p["stop"],p["entry"])
        self.assertGreater(p["profit_guard_floor_net"],0.45)
        self.assertAlmostEqual(estimated_close_net(p,p["stop"]),
                               p["profit_guard_floor_net"],delta=.015)
        # A LATER candle reverses. Only then could an existing stop fill.
        stop=p["stop"]
        process_stops(s,[{"time":180000,"open":stop-.1,"high":3639.21,
                         "low":stop-.4,"close":3639.21,"volume":8}])
        self.assertIsNone(s["position"])
        trade=s["trades"][-1]
        self.assertEqual(trade["reason"],"trailing_stop")
        self.assertGreater(trade["net_after_all_fees"],0.40)
        self.assertIsNotNone(trade["profit_guard_floor_net"])

    def test_legacy_live_position_never_retroactively_arms(self):
        s=self.screenshot_position(enabled=False)
        process_stops(s,[{"time":120000,"open":3633,"high":3634,
                          "low":3623.9,"close":3625.46,"volume":5}])
        self.assertFalse(s["position"]["trailing_active"])
        self.assertEqual(s["position"]["stop"],3645.41353)

    def test_stop_exit_blocks_immediate_reversal_in_same_bar(self):
        s=self.screenshot_position(enabled=False)
        # Reproduce Dec 1: SHORT stops, then old code opened BUY at same time.
        process_stops(s,[{"time":120000,"open":3646.0,"high":3648.0,
                          "low":3644.8,"close":3647.0,"volume":6}])
        self.assertEqual(s["trades"][-1]["reason"],"stop_loss")
        self.assertEqual(s["last_stop_exit"]["at_ms"],120000)
        self.assertFalse(enter_position(s,"BUY",3647.0,120000,
                                        risk_fraction=.0025))
        self.assertFalse(enter_position(s,"BUY",3647.0,300000,
                                        risk_fraction=.0025))
        self.assertTrue(enter_position(s,"BUY",3647.0,360000,
                                       risk_fraction=.0025))
        self.assertEqual(s["position"]["side"],"LONG")

    def test_new_long_protects_favorable_reversal_without_closing_early(self):
        s=fresh_state()
        self.assertTrue(enter_position(s,"BUY",100,60000,risk_fraction=.0025))
        p=s["position"]
        self.assertEqual(p["profit_guard_version"],PROFIT_GUARD_VERSION)
        s["last_processed_minute"]=60000
        process_stops(s,[{"time":120000,"open":100.06,"high":100.30,
                          "low":100,"close":100.24,"volume":5}])
        self.assertTrue(p["trailing_active"])
        self.assertGreater(p["stop"],p["entry"])
        self.assertEqual(len(s["trades"]),0)
        self.assertLessEqual(estimated_open_risk(s),equity(s,100)*RISK+.03)
        stop=p["stop"]
        process_stops(s,[{"time":180000,"open":stop+.02,"high":stop+.04,
                          "low":stop-.04,"close":stop-.02,"volume":4}])
        self.assertIsNone(s["position"])
        self.assertGreater(s["trades"][-1]["net_after_all_fees"],0)

    def test_intra_bar_reversal_does_not_invent_earlier_stop_fill(self):
        s=self.screenshot_position()
        process_stops(s,[{"time":120000,"open":3633,"high":3639.0,
                          "low":3623.9,"close":3638.9,"volume":9}])
        self.assertEqual(len(s["trades"]),0) # no same-candle retroactive stop
        stop=s["position"]["stop"]
        self.assertLess(stop,3638.9)
        process_stops(s,[{"time":180000,"open":3639.0,"high":3640.0,
                          "low":3638.6,"close":3639.2,"volume":5}])
        # New stop filled at worse open rather than assuming a past profit.
        self.assertEqual(len(s["trades"]),1)
        self.assertLess(s["trades"][0]["net_after_all_fees"],0)


if __name__=="__main__":
    unittest.main()
