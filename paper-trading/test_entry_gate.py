"""Two-minute signal-triggered AI budget allocation tests."""
import datetime as dt
import importlib.util
import pathlib
import unittest

spec=importlib.util.spec_from_file_location("entry_gate",pathlib.Path(__file__).with_name("entry_gate.py"))
g=importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
NOW=dt.datetime(2026,11,30,17,0,0,tzinfo=dt.timezone.utc)
RECENT=(NOW-dt.timedelta(minutes=8)).isoformat()
VALID={
    "2m":{"status":"ok","rsi14":42,"rsi_previous":40,"stoch_k":35,"stoch_d":28,"signals":[]},
    "3m":{"status":"ok","rsi14":45,"rsi_previous":44,"stoch_k":44,"stoch_d":40,"signals":[]},
}


class GateTests(unittest.TestCase):
    def test_mandatory_review_for_existing_paper_position(self):
        result=g.should_review_with_ai({"candidates":[]}, {}, {"side":"LONG"}, RECENT, NOW)
        self.assertEqual(result[0],True)
        self.assertEqual(result[1],"active_position_requires_ai_review")

    def test_confirmed_breakout_gets_agent_attention(self):
        review={"candidates":[{"pattern":"bullish_volume_breakout","side":"BUY","relative_volume":1.55}]}
        self.assertTrue(g.should_review_with_ai(review,{},None,RECENT,NOW)[0])

    def test_ema_or_vwap_candidate_with_meaningful_volume(self):
        review={"candidates":[{"pattern":"bullish_vwap_rejection","side":"BUY","relative_volume":0.9}]}
        self.assertTrue(g.should_review_with_ai(review,{},None,RECENT,NOW)[0])

    def test_early_reversal_with_2m_3m_momentum_alignment(self):
        review={"candidates":[{"pattern":"bullish_ema_pullback","side":"BUY","relative_volume":0.53}]}
        self.assertEqual(g.should_review_with_ai(review,VALID,None,RECENT,NOW)[1],
                         "candidate_with_aligned_2m_3m_momentum")

    def test_no_AI_tokens_wasted_on_unsupported_weak_signal(self):
        review={"candidates":[{"pattern":"bullish_higher_low_continuation","side":"BUY","relative_volume":0.26}],
                "relative_volume":0.26}
        eligible,reason=g.should_review_with_ai(review,VALID,None,RECENT,NOW)
        self.assertFalse(eligible)
        self.assertIn("no_recent",reason)

    def test_crossover_near_extreme_with_volume(self):
        frames={k:dict(v) for k,v in VALID.items()}
        frames["2m"]["signals"]=["stoch_bullish_cross_near_oversold"]
        review={"candidates":[],"relative_volume":1.4}
        self.assertEqual(g.should_review_with_ai(review,frames,None,RECENT,NOW)[1],
                         "oversold_momentum_turn_on_strong_volume")

    def test_periodic_review_limits_no_trade_blindspots(self):
        past=(NOW-dt.timedelta(minutes=121)).isoformat()
        self.assertEqual(g.should_review_with_ai({"candidates":[]}, {}, None,past,NOW)[1],
                         "periodic_full_market_review")
        self.assertEqual(g.should_review_with_ai({"candidates":[]}, {}, None,None,NOW)[1],
                         "first_ai_review")

    def test_scanner_state_is_bounded_and_not_fake_orders(self):
        state={}
        for n in range(130):
            g.append_scan(state,NOW,n*120000,False,"not_qualified",
                          {"candidates":[{"pattern":"sample","side":"BUY","relative_volume":0.3}]})
        self.assertEqual(len(state["scanner_history"]),120)
        self.assertFalse(state["last_scanner_decision"]["agents_called"])
        self.assertNotIn("position",state)


if __name__=="__main__":
    unittest.main()
