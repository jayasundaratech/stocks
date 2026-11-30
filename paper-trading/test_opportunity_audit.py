"""Tests for forward-only XAUT paper opportunity performance audit."""
import importlib.util
import pathlib
import unittest

spec=importlib.util.spec_from_file_location("opportunity",pathlib.Path(__file__).with_name("opportunity_audit.py"))
p=importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def sample_state():
    state={}
    review={"last_closed_candle":120000,
            "candidates":[{"pattern":"bullish_volume_breakout",
                           "side":"BUY","price":100.0,
                           "invalidation_level":99.5,"relative_volume":1.8}]}
    p.record_review(state,review,[{"agent":"Market Finder","stance":"HOLD","confidence":0.7}],
                    "HOLD","hold_or_consensus_rejected","Weak cross")
    return state


def minute(close_offset,close,low=None,high=None):
    # signal close is T=240000ms, 1m bar begins at its ending time-60000
    end=240000+close_offset*60000
    return {"time":end-60000,"open":close,"high":high if high is not None else close+0.1,
            "low":low if low is not None else close-0.1,
            "close":close,"volume":2}


class AuditTests(unittest.TestCase):
    def test_hold_candidate_not_a_paper_trade(self):
        state=sample_state()
        entry=state["entry_audit_history"][0]
        self.assertEqual(entry["decision"],"HOLD")
        self.assertEqual(entry["outcome"],"hold_or_consensus_rejected")
        self.assertEqual(entry["entries"][0]["future_observations"],{})
        self.assertNotIn("position",state)

    def test_no_future_price_or_lookahead_before_horizon(self):
        state=sample_state()
        bars=[minute(0,100),minute(1,100.2),minute(2,100.4),minute(3,100.8)]
        p.evaluate_matured_reviews(state,bars)
        self.assertNotIn("5m",state["entry_audit_history"][0]["entries"][0]["future_observations"])
        bars.extend([minute(4,101),minute(5,101.5)])
        p.evaluate_matured_reviews(state,bars)
        obs=state["entry_audit_history"][0]["entries"][0]["future_observations"]
        self.assertAlmostEqual(obs["5m"]["after_estimated_costs_pct"],1.38)
        self.assertFalse(obs["5m"]["fixed_protective_stop_touched"])
        self.assertNotIn("15m",obs)

    def test_stop_touch_is_not_counted_as_safe_historical_win(self):
        state=sample_state()
        bars=[minute(0,100)]+[minute(i,100+0.4*i,low=99.6 if i==2 else None)
                                   for i in range(1,6)]
        p.evaluate_matured_reviews(state,bars)
        obs=state["entry_audit_history"][0]["entries"][0]["future_observations"]["5m"]
        self.assertGreater(obs["after_estimated_costs_pct"],0)
        self.assertTrue(obs["fixed_protective_stop_touched"])

    def test_gaps_cannot_create_measured_outcome(self):
        state=sample_state()
        bars=[minute(0,100),minute(1,101),minute(2,102),minute(4,104),minute(5,105)]
        p.evaluate_matured_reviews(state,bars)
        self.assertNotIn("5m",state["entry_audit_history"][0]["entries"][0]["future_observations"])

    def test_audit_history_is_bounded(self):
        state={}
        for i in range(125):
            p.record_review(state,{"last_closed_candle":i*120000,"candidates":[]},
                            [],"HOLD","hold_or_consensus_rejected","No setup")
        self.assertEqual(len(state["entry_audit_history"]),120)
        self.assertEqual(state["entry_audit_history"][0]["signal_candle"],5*120000)


if __name__=="__main__":
    unittest.main()
