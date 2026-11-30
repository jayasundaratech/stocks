"""Offline tests for causal multi-timeframe pattern histories and outcomes."""
import importlib.util
import math
import pathlib
import unittest

base=pathlib.Path(__file__).parent
spec=importlib.util.spec_from_file_location("historical_pattern_engine",base/"history_review.py")
h=importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def candles(count=500):
    start=1700000100000  # UTC 5-minute aligned
    start=start//300000*300000
    rows=[]
    for i in range(count):
        p=100+1.2*math.sin(i/16)+0.4*math.sin(i/7)+.002*i
        rows.append({"time":start+i*60000,"open":p-.06,"high":p+.25,
                     "low":p-.27,"close":p,"volume":10+i%5})
    return rows


class HistoricalReviewTests(unittest.TestCase):
    def test_historical_examples_are_mature_not_future_peeks(self):
        rows=candles()
        now=rows[-1]["time"]+60000
        result=h.analyze_history(rows,now)
        self.assertEqual(result["status"],"ok")
        self.assertGreater(result["historical_samples"],0)
        self.assertEqual(result["anchor_timeframe"],"5m")
        self.assertEqual(result["max_similarity"],15)
        current=result["latest"]["at"]
        self.assertTrue(all(x["at"]+30*60000<=current for x in result["analogues"]))
        self.assertTrue(all(set(x["forward_price_change_pct"])=={"15m","30m"} for x in result["analogues"]))

    def test_unfinished_or_future_minutes_cannot_change_history(self):
        rows=candles()
        now=rows[-1]["time"]+60000
        before=h.analyze_history(rows,now)
        future={"time":now,"open":1000,"high":1200,"low":900,
                "close":1100,"volume":999999}
        after=h.analyze_history(rows+[future],now)
        self.assertEqual(before,after)

    def test_outcomes_are_measured_after_anchor_not_in_features(self):
        rows=candles()
        lookup={x["time"]:x for x in rows}
        at=rows[250]["time"]
        self.assertIsNone(h._forward_returns(lookup,at-30000))
        measured=h._forward_returns(lookup,at)
        self.assertIsNotNone(measured)
        self.assertEqual(len(measured),2)
        for k,minutes in (("15m",15),("30m",30)):
            expected=100*(lookup[at+(minutes-1)*60000]["close"]/
                          lookup[at-60000]["close"]-1)
            self.assertAlmostEqual(measured[k],round(expected,4))

    def test_as_of_features_cannot_access_later_crosses(self):
        rows=candles()
        at=rows[420]["time"]
        snap=h._pattern(rows,at)
        modified=list(rows)
        for i in range(421,len(rows)):
            item=dict(modified[i]);item["close"]=9999
            item["high"]=10000;item["low"]=1
            modified[i]=item
        self.assertEqual(snap,h._pattern(modified,at))

    def test_no_history_fails_without_fabricated_analogues(self):
        rows=candles(90)
        result=h.analyze_history(rows,rows[-1]["time"]+60000)
        self.assertIn(result["status"],("insufficient_history","no_mature_examples"))
        self.assertEqual(result.get("analogues",[]),[])

    def test_archive_survives_later_window_and_no_cross_venue_reuse(self):
        first=candles()
        now=first[-1]["time"]+60000
        a=h.analyze_history(first,now,source="gate_futures")
        self.assertEqual(a["status"],"ok")
        self.assertGreater(len(a["archive"]),0)
        last_time=a["archive"][-1]["at"]
        # Advance the same market 4 hours without rereading older bars:
        # previously archived mature setups must still be present.
        later=[]
        for i in range(240):
            prior=first[-1]["close"]
            price=prior+math.sin(i/8)
            later.append({"time":now+i*60000,"open":price-.05,
                          "high":price+.3,"low":price-.3,
                          "close":price,"volume":10})
        combined=(first+later)[-500:]
        b=h.analyze_history(combined,later[-1]["time"]+60000,
                            source="gate_futures",archive=a["archive"])
        self.assertTrue(any(x["at"]==last_time for x in b["archive"]))
        other=h.analyze_history(combined,later[-1]["time"]+60000,
                                source="bybit",archive=a["archive"])
        self.assertTrue(all(x["source"]=="bybit" for x in other["archive"]))

    def test_higher_timeframe_context_uses_only_closed_native_candles(self):
        rows=candles()
        end=(rows[-1]["time"]+60000)//300000*300000
        native={}
        for tf in (15,30):
            length=tf*60000
            native[tf]=[]
            for i in range(110):
                t=end-(110-i)*length
                value=100+1.8*math.sin(i/6)
                native[tf].append({"time":t,"open":value-.1,
                                  "high":value+.2,"low":value-.3,
                                  "close":value,"volume":7})
        before=h._pattern(rows,end,native)
        self.assertIsNotNone(before)
        changed={tf:[dict(x) for x in values] for tf,values in native.items()}
        for tf,values in changed.items():
            values.append({"time":end,"open":999,"high":1000,
                           "low":1,"close":999,"volume":100})
        self.assertEqual(before,h._pattern(rows,end,changed))

    def test_similarity_uses_fast_timeframe_and_candle_structure(self):
        rows=candles()
        at=rows[-1]["time"]+60000
        current=h._pattern(rows,(at//300000)*300000)
        self.assertIsNotNone(current)
        self.assertEqual(h._similarity(current,current),15)
        other={"frames":{tf:dict(v) for tf,v in current["frames"].items()},
               "lead":dict(current["lead"])}
        other["frames"]["2m"]["stoch_zone"]="opposite"
        other["frames"]["3m"]["rsi_slope"]="opposite"
        self.assertEqual(h._similarity(current,other),13)

if __name__=="__main__":
    unittest.main()
