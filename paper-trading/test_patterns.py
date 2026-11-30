"""Offline tests for completed-candle rejection and pullback review candidates."""
import importlib.util
import pathlib
import unittest

path = pathlib.Path(__file__).with_name("patterns.py")
spec = importlib.util.spec_from_file_location("paper_patterns", path)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def candles(count=30):
    out=[]
    for i in range(count):
        out.append({"time": (i+1)*120000, "open":100, "high":100.1,
                    "low":99.9, "close":100, "volume":20})
    return out


def minutes_from(two):
    out=[]
    for row in two:
        for offset in (0,60000):
            out.append({"time":row["time"]+offset,"open":row["open"],
                        "high":row["high"],"low":row["low"],
                        "close":row["close"],"volume":row["volume"]/2})
    return out


class PatternTests(unittest.TestCase):
    def test_bearish_vwap_rejection_and_ema_pullback(self):
        b=candles()
        b[-1].update(open=100.3,high=100.6,low=99.75,close=99.85)
        results=p.analyze_setups(minutes_from(b),b)
        patterns={x["pattern"] for x in results["candidates"]}
        self.assertIn("bearish_vwap_rejection",patterns)
        self.assertIn("bearish_ema_pullback",patterns)
        self.assertEqual(results["last_closed_candle"],b[-1]["time"])
        self.assertTrue(all(x["status"]=="review_only" for x in results["candidates"]))

    def test_bullish_vwap_and_ema_reclaim(self):
        b=candles()
        b[-1].update(open=99.7,high=100.3,low=99.4,close=100.2)
        patterns={x["pattern"] for x in p.analyze_setups(minutes_from(b),b)["candidates"]}
        self.assertIn("bullish_vwap_rejection",patterns)
        self.assertIn("bullish_ema_pullback",patterns)

    def test_neutral_price_action_does_not_force_entry(self):
        b=candles()
        review=p.analyze_setups(minutes_from(b),b)
        self.assertFalse(review["candidates"])

    def test_simple_lower_highs_and_lows_are_detected(self):
        b=candles()
        for i,(hi,lo) in enumerate([(104,99),(103,98),(102,97),(101,96),(100,95),(99,94)]):
            b[-7+i].update(high=hi,low=lo,open=97,close=96.5)
        b[-1].update(open=96.5,high=97.0,low=95,close=95.5)
        patterns={x["pattern"] for x in p.analyze_setups(minutes_from(b),b)["candidates"]}
        self.assertIn("bearish_lower_high_continuation",patterns)

    def test_empty_history_and_zero_volume(self):
        self.assertEqual(p.analyze_setups([],[])["candidates"],[])
        b=candles()
        for x in b:x["volume"]=0
        self.assertIsNone(p.analyze_setups(minutes_from(b),b)["utc_day_vwap"])

    def test_review_does_not_consume_unconfirmed_next_candle(self):
        b=candles()
        result=p.analyze_setups(minutes_from(b),b)
        b.append({"time":b[-1]["time"]+120000,"open":100,
                  "high":9999,"low":1,"close":9000,"volume":1000})
        older=p.analyze_setups(minutes_from(b[:-1]),b[:-1])
        self.assertEqual(result,older)


if __name__=="__main__":
    unittest.main()
