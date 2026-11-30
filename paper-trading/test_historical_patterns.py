"""Historical 5m-led / 3m-2m RSI and StochRSI pattern study tests."""
import importlib.util
import math
import pathlib
import unittest
from unittest.mock import patch

ROOT=pathlib.Path(__file__).parent
spec=importlib.util.spec_from_file_location("historical_study",ROOT/"historical_patterns.py")
h=importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def minute_bars(n=700):
    # Deliberately aligned to UTC 30-minute bar boundaries.
    start=1800000000000
    rows=[]
    for i in range(n):
        price=100+4*math.sin(i/18)+1.4*math.sin(i/5)
        rows.append({"time":start+i*60000,"open":price-.1,
                     "high":price+.4,"low":price-.5,
                     "close":price,"volume":30+10*math.cos(i/7)})
    return rows


class HistoryStudyTests(unittest.TestCase):
    def test_oscillator_timeline_only_contains_closed_bars(self):
        mins=minute_bars()
        cut=mins[-1]["time"]+60000
        five=h.aggregate_closed(mins,5,cut)
        points=h.timeline(five,5,cut)
        self.assertTrue(points)
        self.assertTrue(all(p["time"]<=cut for p in points))
        self.assertTrue(all(p["cross"] in (None,"bullish","bearish") for p in points))

    def test_5m_lead_requires_later_closed_3m_and_2m_crosses(self):
        lead={"time":1800000300000}
        history=[{"time":lead["time"]-60000,"cross":"bullish","k":20,"d":15,"rsi":35},
                 {"time":lead["time"],"cross":"bullish","k":25,"d":19,"rsi":40},
                 {"time":lead["time"]+3*60000,"cross":"bullish","k":29,"d":24,"rsi":43},
                 {"time":lead["time"]+18*60000,"cross":"bullish","k":50,"d":45,"rsi":50}]
        matches=h._followers(lead,"bullish",history)
        self.assertEqual([v["at"] for v in matches],
                         [lead["time"],lead["time"]+180000])
        self.assertNotIn(lead["time"]-60000,[v["at"] for v in matches])
        self.assertNotIn(lead["time"]+18*60000,[v["at"] for v in matches])

    def test_followup_oscillator_changes_do_not_use_future_bars(self):
        lead=1800000300000
        history=[
            {"time":lead,"rsi":39,"k":15,"d":10},
            {"time":lead+180000,"rsi":44,"k":35,"d":20},
            {"time":lead+600000,"rsi":65,"k":80,"d":75},
        ]
        early=h._follow_trajectory(lead,history,lead+180000)
        self.assertEqual(early["rsi_delta"],5)
        self.assertEqual(early["k_delta"],20)
        self.assertEqual(early["end_at"],lead+180000)
        self.assertFalse(early["fully_observed"])
        later=h._follow_trajectory(lead,history,lead+900000)
        self.assertEqual(later["k_delta"],65)
        self.assertTrue(later["fully_observed"])

    def test_future_outcomes_only_after_completed_horizon(self):
        t=1800000300000
        bars={t:{"close":100},t+5*60000:{"close":102},
              t+15*60000:{"close":104},t+30*60000:{"close":105}}
        event={"time":t,"direction":"bullish"}
        partial=h._outcomes(event,bars,t+5*60000)
        self.assertEqual(list(partial["horizons"]),["5m"])
        self.assertEqual(partial["horizons"]["5m"]["directional_return_pct"],2)
        later=h._outcomes(event,bars,t+30*60000)
        self.assertEqual(len(later["horizons"]),3)
        self.assertEqual(later["horizons"]["30m"]["price_return_pct"],5)

    def test_historical_evidence_is_source_bound_and_bounded(self):
        mins=minute_bars()
        cut=mins[-1]["time"]+60000
        study=h.study_historical_sequences(mins,cut,source="gate_futures")
        self.assertIn(study["status"],("ok","no_leading_events"))
        self.assertEqual(study["source"],"gate_futures")
        if study["status"]=="ok":
            self.assertLessEqual(len(study["events"]),8)
            self.assertLessEqual(len(study["matched_historical_examples"]),3)
            for event in study["events"]:
                self.assertLessEqual(event["time"],cut)
                self.assertEqual(event["lead"]["price"],round(event["lead"]["price"],4))
                self.assertEqual(set(event["context_at_lead"]),{"2m","3m","15m","30m"})
                for frame in ("3m","2m"):
                    self.assertTrue(all(x["at"]>=event["time"]
                                        for x in event["followers_after_lead"][frame]))
                    self.assertTrue(all(x["at"]<=min(cut,event["time"]+15*60000)
                                        for x in event["followers_after_lead"][frame]))
                for frame in ("2m","3m","15m","30m"):
                    context=event["context_at_lead"][frame]
                    if context.get("time") is not None:
                        self.assertLessEqual(context["time"],event["time"])

    def test_prefix_invariance_prevents_historical_lookahead(self):
        mins=minute_bars()
        cut=mins[-1]["time"]+60000
        base=h.study_historical_sequences(mins,cut)
        later=h.study_historical_sequences(mins+[{"time":cut,
                        "open":900,"high":1100,"low":800,
                        "close":1000,"volume":999}],cut)
        self.assertEqual(base,later)

    def test_missing_history_does_not_fake_sequences(self):
        mins=minute_bars(10)
        study=h.study_historical_sequences(mins,mins[-1]["time"]+60000)
        self.assertEqual(study["status"],"insufficient_history")
        self.assertEqual(study["events"],[])

    def test_all_pattern_families_are_classified_without_orders(self):
        lead=h._events([
            {"time":1,"k":12,"d":15,"zone":"oversold","rsi":39,"cross":None},
            {"time":2,"k":24,"d":20,"zone":"mid","rsi":42,"cross":"bullish"},
            {"time":3,"k":89,"d":83,"zone":"overbought","rsi":55,"cross":None},
            {"time":4,"k":77,"d":82,"zone":"mid","rsi":48,"cross":"bearish"}])
        self.assertEqual(lead[0][1:3],("bullish","extreme_cross"))
        self.assertEqual(lead[-1][1:3],("bearish","extreme_cross"))


if __name__=="__main__":
    unittest.main()
