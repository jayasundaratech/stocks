"""As-of candle regression for experimental XAUT price-discovery breakouts.

These are algorithm correctness checks; simulated fixtures are NOT an observed
trading edge or a replacement for held-out historical price-data evaluation.
"""
import unittest
from market_structure import plan_structural_entry, structure_snapshot, modeled_reward_to_risk
from paper_probe import select_probe
from run import fresh_state, open_paper_probe, estimated_open_risk, equity, RISK


class PriceDiscoveryTests(unittest.TestCase):
    def bars(self, direction="SELL", version="fresh"):
        sign = -1 if direction == "SELL" else 1
        bars=[]
        for i in range(49):
            close=100 + sign * i * 0.035
            bars.append({"time":120000*i,
                "open":close-sign*0.025,"high":close+0.24,
                "low":close-0.24,"close":close,"volume":12})
        prev_low = min(b["low"] for b in bars[-20:])
        prev_high = max(b["high"] for b in bars[-20:])
        edge=prev_low if direction=="SELL" else prev_high
        close=edge+sign*.23
        if version=="late":
            close=edge+sign*1.2
        if version=="false_break":
            close=edge-sign*.02
        if direction=="SELL":
            signal={"time":120000*49,"open":edge,"high":edge+.03,
                    "low":close-.03,"close":close,"volume":96}
        else:
            signal={"time":120000*49,"open":edge,"high":close+.03,
                    "low":edge-.03,"close":close,"volume":96}
        bars.append(signal)
        return bars

    def candidate(self, bars, direction="SELL"):
        mark=bars[-1]["close"]
        return {"side":direction,
                "pattern":"bearish_volume_breakdown" if direction=="SELL" else "bullish_volume_breakout",
                "price":mark,
                "relative_volume":2.5,
                "invalidation_level":mark + (0.24 if direction=="SELL" else -0.24)}

    def test_previous_range_excludes_breakout_candle(self):
        bars=self.bars("SELL")
        s=structure_snapshot(bars,bars[-1]["close"])
        self.assertEqual(s["status"],"ok")
        self.assertTrue(s["closed_breakout_down"])
        self.assertFalse(s["closed_breakout_up"])
        self.assertLess(bars[-1]["close"],s["prior_range_low_20"])
        # Legacy includes the current wick, falsely appearing as 'just matched'.
        self.assertLess(s["range_low_20"],s["prior_range_low_20"])
        self.assertGreater(s["atr_2m"],0)
        buy=self.bars("BUY")
        u=structure_snapshot(buy,buy[-1]["close"])
        self.assertTrue(u["closed_breakout_up"])
        self.assertGreater(buy[-1]["close"],u["prior_range_high_20"])

    def test_qualified_fresh_discovery_long_and_short_paper_entry(self):
        for side in ("BUY","SELL"):
            with self.subTest(side=side):
                bars=self.bars(side)
                mark=bars[-1]["close"]
                plan,reason=plan_structural_entry(self.candidate(bars,side),bars,mark,2.5)
                self.assertEqual(reason,"experimental_price_discovery_breakout")
                self.assertEqual(plan["entry_mode"],"experimental_price_discovery")
                self.assertTrue(plan["projection_not_guaranteed"])
                self.assertGreater(plan["projected_target_net_reward_risk"]["net_reward_to_risk"],1)
                self.assertLess(plan["extension_beyond_prior_range_atr"],.75)
                self.assertTrue((plan["initial_stop"]>mark) if side=="SELL" else (plan["initial_stop"]<mark))
                state=fresh_state()
                now=bars[-1]["time"]+120000+10000
                reviewed={"last_closed_candle":bars[-1]["time"],
                    "ema9":99 if side=="SELL" else 101,
                    "ema21":100 if side=="SELL" else 100,
                    "candidates":[self.candidate(bars,side)]}
                # Two independent families: trend, directional candle, volume.
                proposal,why=select_probe(state,reviewed,bars,mark,
                    {"market_type":"linear_perpetual","pair":"XAUTUSDT","provider":"gate_futures"},
                    now,"2026-12-02")
                self.assertEqual(why,"qualified_directional_paper_probe")
                self.assertEqual(proposal["entry_mode"],"experimental_price_discovery")
                self.assertTrue(open_paper_probe(state,proposal,mark,now,"2026-12-02T00:40:00+00:00"))
                self.assertEqual(state["position"]["origin"],"quantitative_paper_probe")
                self.assertLessEqual(estimated_open_risk(state),equity(state,mark)*RISK+.05)

    def test_extended_move_is_rejected_not_chased(self):
        bars=self.bars("SELL","late")
        mark=bars[-1]["close"]
        plan,why=plan_structural_entry(self.candidate(bars),bars,mark,8.3)
        self.assertIsNone(plan)
        self.assertEqual(why,"price_discovery_chasing_overextended_price")

    def test_weak_volume_cannot_substitute_for_missing_support(self):
        bars=self.bars("SELL")
        mark=bars[-1]["close"]
        plan,why=plan_structural_entry(self.candidate(bars),bars,mark,.845)
        self.assertIsNone(plan)
        self.assertEqual(why,"price_discovery_insufficient_break_volume")

    def test_failed_breakout_does_not_enter(self):
        bars=self.bars("SELL","false_break")
        mark=bars[-1]["close"]
        plan,why=plan_structural_entry(self.candidate(bars),bars,mark,5.0)
        self.assertIsNone(plan)
        self.assertEqual(why,"price_discovery_no_prior_20bar_close_break")

    def test_target_is_hypothesis_not_verified_support(self):
        bars=self.bars("SELL")
        mark=bars[-1]["close"]
        plan,why=plan_structural_entry(self.candidate(bars),bars,mark,3.0)
        self.assertEqual(why,"experimental_price_discovery_breakout")
        self.assertIsNone(plan["nearest_opposing_pivot"])
        self.assertLess(plan["hypothetical_projected_target"],mark)


if __name__=="__main__":
    unittest.main()
