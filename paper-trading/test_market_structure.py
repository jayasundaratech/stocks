"""Chronological, closed-candle tests for support/resistance and runner decisions."""
import unittest

from market_structure import (structure_snapshot, plan_structural_entry,
                              modeled_reward_to_risk, trend_runner_distance)
from run import enter_position, fresh_state, estimated_open_risk, RISK, equity


class StructureTests(unittest.TestCase):
    def bars(self, count=42, start=100.0, half_range=0.12):
        result=[]
        for i in range(count):
            result.append({"time":i*120000, "open":start,
                           "close":start, "high":start+half_range,
                           "low":start-half_range, "volume":15})
        return result

    def test_confirmed_pivots_are_prior_closed_candles(self):
        b=self.bars()
        b[20]["low"]=99.5
        b[28]["high"]=100.7
        snap=structure_snapshot(b,100.0)
        self.assertEqual(snap["status"],"ok")
        self.assertEqual(snap["support"],99.5)
        self.assertEqual(snap["resistance"],100.7)
        self.assertEqual(snap["support_confirmed_at"],b[22]["time"])
        self.assertEqual(snap["resistance_confirmed_at"],b[30]["time"])
        # A high in the LAST closed bar is NOT yet a confirmed pivot.
        b[-1]["high"]=105
        self.assertEqual(structure_snapshot(b,100.0)["resistance"],100.7)

    def test_structural_buy_and_sell_stop_plans(self):
        for side in ("BUY","SELL"):
            with self.subTest(side=side):
                b=self.bars(43)
                b[20]["low"]=99.75 if side=="BUY" else 99.05
                b[28]["high"]=100.95 if side=="BUY" else 100.25
                last=b[-1]
                last["open"]=99.8 if side=="BUY" else 100.2
                last["close"]=100
                last["high"]=100.1 if side=="BUY" else 100.23
                last["low"]=99.76 if side=="BUY" else 99.9
                candidate={"side":side, "pattern":"bullish_ema_pullback" if side=="BUY" else "bearish_ema_pullback",
                           "invalidation_level":99.74 if side=="BUY" else 100.26}
                plan,reason=plan_structural_entry(candidate,b,100,1.25)
                self.assertEqual(reason,"causal_structural_entry_verified")
                self.assertIsNotNone(plan)
                self.assertTrue(plan["initial_stop"]<100 if side=="BUY" else plan["initial_stop"]>100)
                self.assertGreaterEqual(plan["stop_distance_pct"],0.27)
                self.assertLessEqual(plan["stop_distance_pct"],0.85)
                self.assertGreaterEqual(
                    plan["nearest_pivot_net_reward_risk"]["net_reward_to_risk"],1.0)

    def test_entry_rejects_resistance_inside_trading_cost_room(self):
        b=self.bars(43,half_range=0.06)
        b[22]["high"]=100.12
        b[-1].update({"open":99.92,"close":100,"high":100.05,"low":99.9})
        candidate={"side":"BUY","pattern":"bullish_ema_pullback",
                   "invalidation_level":99.7}
        plan,reason=plan_structural_entry(candidate,b,100,1.1)
        self.assertIsNone(plan)
        self.assertEqual(reason,"nearby_opposing_confirmed_pivot_after_costs")

    def test_structural_stop_wide_rejected_not_silently_capped(self):
        b=self.bars(43)
        b[-1].update({"open":99.8,"close":100,"high":100.1,"low":99.7})
        candidate={"side":"BUY","pattern":"bullish_ema_pullback",
                   "invalidation_level":98.0}
        plan,reason=plan_structural_entry(candidate,b,100,1.3)
        self.assertIsNone(plan)
        self.assertEqual(reason,"stop_too_wide_for_structural_risk_cap")

    def test_wider_stop_resizes_position_instead_of_increasing_dollar_risk(self):
        old=fresh_state()
        new=fresh_state()
        self.assertTrue(enter_position(old,"BUY",100,10000,risk_fraction=0.0025))
        self.assertTrue(enter_position(new,"BUY",100,10000,risk_fraction=0.0025,
                                       stop_override=99.4,structure_plan={"support":99.6}))
        self.assertLess(new["position"]["quantity"],old["position"]["quantity"])
        self.assertEqual(new["position"]["strategy_version"],"structure_v2")
        self.assertLessEqual(estimated_open_risk(new),equity(new,100)*RISK+.02)
        self.assertFalse(enter_position(fresh_state(),"BUY",100,10000,
                                        stop_override=98.0))

    def test_december_first_long_was_below_one_to_one_net_reward_risk(self):
        # Actual LONG 3647.3693; target resistance 3663.11;
        # downside structural stop 3629.2277.
        raw=modeled_reward_to_risk("BUY",3646.64,3629.227685,3663.11)
        self.assertIsNotNone(raw)
        self.assertLess(raw["net_reward_to_risk"],.60)
        self.assertGreater(raw["net_reward_to_risk"],.50)
        # The same logic works symmetrically for shorts.
        short=modeled_reward_to_risk("SELL",3650,3675,3645)
        self.assertIsNotNone(short)
        self.assertLess(short["net_reward_to_risk"],1.0)

    def test_causal_entry_plan_rejects_favorable_looking_low_rr_breakout(self):
        bars=self.bars(43,start=3646.64,half_range=1.0)
        bars[20]["low"]=3638.82
        bars[28]["high"]=3663.11
        bars[-1].update({"open":3644.0,"high":3646.8,
                          "low":3643.9,"close":3646.64})
        candidate={"side":"BUY","pattern":"bullish_volume_breakout",
                   "invalidation_level":3629.65}
        plan,reason=plan_structural_entry(candidate,bars,3646.64,1.697)
        self.assertIsNone(plan)
        self.assertEqual(reason,"insufficient_net_reward_to_risk_at_nearest_pivot")

    def test_december_first_late_short_has_no_verified_downside_support(self):
        # Dec 1 paper SHORT opened at 3615.3968 after 2m price collapsed
        # below previous 20-bar floor 3623.90. The prior code skipped
        # reward/risk entirely when target-side support was absent.
        b=self.bars(43,start=3638.0,half_range=1.5)
        b[27]["high"]=3640.86
        b[35]["low"]=3623.90
        b[-1].update({"open":3623.2,"high":3623.3,
                      "low":3615.5,"close":3616.12})
        plan,reason=plan_structural_entry(
            {"side":"SELL","pattern":"bearish_lower_high_continuation",
             "invalidation_level":3640.0},b,3616.12,2.701)
        self.assertIsNone(plan)
        # The price-discovery route now distinguishes 'no pivot' from a
        # late chase. This saved 3616.12 short must STILL be rejected.
        self.assertEqual(reason,"price_discovery_chasing_overextended_price")

    def test_overextended_short_rejected_even_with_old_distant_support(self):
        # Historical support well below entry is not enough to chase a
        # breakout multiple ATRs past the recent range floor.
        b=self.bars(43,start=3638.0,half_range=1.5)
        b[6]["low"]=3579.0   # confirmed older 2m support outside last 20
        b[27]["high"]=3640.86
        b[35]["low"]=3623.90
        b[-1].update({"open":3623.2,"high":3623.3,
                      "low":3615.5,"close":3616.12})
        plan,reason=plan_structural_entry(
            {"side":"SELL","pattern":"bearish_lower_high_continuation",
             "invalidation_level":3640.0},b,3616.12,2.701)
        self.assertIsNone(plan)
        self.assertEqual(reason,"overextended_beyond_prior_range_atr")

    def test_overextended_long_symmetric_rejection(self):
        b=self.bars(43,start=100.0,half_range=.12)
        b[6]["high"]=102.0  # confirmed older resistance
        b[25]["low"]=99.55
        b[-1].update({"open":100.9,"high":101.8,"low":100.8,"close":101.7})
        plan,reason=plan_structural_entry(
            {"side":"BUY","pattern":"bullish_volume_breakout",
             "invalidation_level":101.2},b,101.7,2.5)
        self.assertIsNone(plan)
        self.assertEqual(reason,"overextended_beyond_prior_range_atr")

    def test_trending_runner_widens_distance_but_not_choppy_trades(self):
        candles=[]
        for i in range(31):
            price=100+i*.08
            candles.append({"time":i*60000,"open":price-.03,
                            "high":price+.01,"low":price-.05,
                            "close":price,"volume":10})
        base=.0035
        self.assertGreater(trend_runner_distance(candles,"LONG",base),base)
        self.assertEqual(trend_runner_distance(candles,"SHORT",base),base)
        candles[-1]["close"]=100
        self.assertEqual(trend_runner_distance(candles,"LONG",base),base)


if __name__ == "__main__":
    unittest.main()
