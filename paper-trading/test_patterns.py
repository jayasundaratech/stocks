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

    def test_large_volume_confirmed_bullish_breakout(self):
        b=candles(35)
        # The prior six candles form an identifiable resistance ceiling.
        b[-2].update(open=99.96,high=100.35,low=99.95,close=100.30,volume=40)
        b[-1].update(open=100.25,high=101.2,low=100.24,close=101.1,volume=120)
        result=p.analyze_setups(minutes_from(b),b)
        self.assertIn("bullish_volume_breakout",
                      {x["pattern"] for x in result["candidates"]})
        self.assertTrue(all(x["status"]=="review_only" for x in result["candidates"]))

    def test_mirror_bearish_volume_breakdown(self):
        b=candles(35)
        b[-2].update(open=100.04,high=100.05,low=99.65,close=99.70,volume=40)
        b[-1].update(open=99.75,high=99.76,low=98.8,close=98.9,volume=120)
        result=p.analyze_setups(minutes_from(b),b)
        self.assertIn("bearish_volume_breakdown",
                      {x["pattern"] for x in result["candidates"]})

    def test_reversal_will_not_fire_on_small_body_or_low_volume(self):
        b=candles(35)
        b[-2].update(open=99.96,high=100.35,low=99.95,close=100.30,volume=20)
        b[-1].update(open=100.35,high=101.2,low=100.3,close=100.4,volume=1)
        signals={x["pattern"] for x in p.analyze_setups(minutes_from(b),b)["candidates"]}
        self.assertNotIn("bullish_volume_breakout",signals)
        self.assertNotIn("bullish_capitulation_reversal",signals)

    def test_backfill_records_past_candidates_without_opening_orders(self):
        b=candles(38)
        b[-4].update(open=99.96,high=100.35,low=99.95,close=100.30,volume=40)
        b[-3].update(open=100.25,high=101.2,low=100.24,close=101.1,volume=120)
        mins=minutes_from(b)
        result=p.audit_unreviewed_closed_candles(mins,b,b[-5]["time"])
        self.assertGreater(result["count"],0)
        self.assertIn("bullish_volume_breakout",
                      {x["pattern"] for x in result["candidates"]})
        self.assertTrue(all(x["time"]<=b[-2]["time"] for x in result["candidates"]))
        self.assertTrue(all(x["source"]=="historical_closed_candle" for x in result["candidates"]))

    def test_audit_is_invariant_to_future_candles(self):
        b=candles(38)
        b[-4].update(open=99.96,high=100.35,low=99.95,close=100.30,volume=40)
        b[-3].update(open=100.25,high=101.2,low=100.24,close=101.1,volume=120)
        past=p.audit_unreviewed_closed_candles(minutes_from(b),b,b[-5]["time"])
        # Moving only the most recent (currently reviewed) candle must never
        # change historical skipped-candle signal measurements.
        b[-1].update(open=1000,high=1200,low=900,close=1100,volume=10000)
        future=p.audit_unreviewed_closed_candles(minutes_from(b),b,b[-5]["time"])
        self.assertEqual(past,future)

    def test_initial_cycle_does_not_claim_unreviewed_trades(self):
        b=candles(35)
        audit=p.audit_unreviewed_closed_candles(minutes_from(b),b,None)
        self.assertEqual(audit["status"],"no_prior_cycle")
        self.assertEqual(audit["count"],0)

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
