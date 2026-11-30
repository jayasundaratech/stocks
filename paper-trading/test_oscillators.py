"""Offline RSI/StochRSI five-timeframe and divergence checks."""
import importlib.util
import pathlib
import unittest
from unittest.mock import patch

base=pathlib.Path(__file__).parent
spec=importlib.util.spec_from_file_location("oscillator_checks",base/"oscillators.py")
o=importlib.util.module_from_spec(spec)
spec.loader.exec_module(o)

market_spec=importlib.util.spec_from_file_location("oscillator_market",base/"market_data.py")
market=importlib.util.module_from_spec(market_spec)
market_spec.loader.exec_module(market)


def minutes(count=500):
    start=1699999800000
    rows=[]
    for i in range(count):
        price=100+0.06*i/10+2*__import__("math").sin(i/9)
        rows.append({"time":start+i*60000,"open":price,"high":price+.5,
                     "low":price-.5,"close":price,"volume":3})
    return rows


class OscillatorsTests(unittest.TestCase):
    def test_wilder_rsi_strong_uptrend_and_downtrend(self):
        up=o.rsi_series(list(range(60)))[-1]
        down=o.rsi_series(list(range(60,0,-1)))[-1]
        self.assertAlmostEqual(up,100)
        self.assertAlmostEqual(down,0)

    def test_flat_rsi_does_not_fabricate_stoch_crossover(self):
        r=o.rsi_series([100]*60)
        self.assertAlmostEqual(r[-1],50)
        k,d=o.stoch_rsi_series(r)
        self.assertIsNone(k[-1])
        self.assertIsNone(d[-1])

    def test_2_3_5_15_minute_aggregations_use_closed_bars(self):
        bars=minutes(500)
        end=bars[-1]["time"]+60000
        for frame in (2,3,5,15):
            out=o.aggregate_closed(bars,frame,end)
            self.assertTrue(all(x["time"]+frame*60000<=end for x in out))
            self.assertTrue(all(x["time"]%(frame*60000)==0 for x in out))
            self.assertTrue(all(x["volume"]==3*frame for x in out))
        # An active new minute is not a completed five-minute candle.
        extra={"time":end,"open":900,"high":1000,"low":800,"close":999,"volume":300}
        old=o.aggregate_closed(bars,5,end)
        new=o.aggregate_closed(bars+[extra],5,end)
        self.assertEqual(old,new)

    def test_native_30_minute_is_needed_for_full_stoch_warmup(self):
        bars=minutes(500)
        end=bars[-1]["time"]+60000
        result=o.analyze_multi_timeframe(bars,"gate_futures",end)
        self.assertEqual(result["30m"]["status"],"insufficient_history")
        self.assertEqual(result["2m"]["status"],"ok")
        native=[]
        t=end//1800000*1800000
        for i in range(100):
            x=t-(100-i)*1800000
            native.append({"time":x,"open":100,"high":102,"low":98,
                           "close":100+5*__import__("math").sin(i/6),"volume":3})
        result=o.analyze_multi_timeframe(bars,"gate_futures",end,native_frames={30:native})
        self.assertEqual(result["30m"]["status"],"ok")
        self.assertEqual(result["30m"]["source"],"gate_futures (native 30m)")
        self.assertTrue(0<=result["30m"]["stoch_k"]<=100)

    def test_detect_confirmed_bearish_and_bullish_rsi_divergence(self):
        bars=[]
        values=[90,91,93,92,90,91,95,92,90,89,90,91]
        for i,value in enumerate(values):
            bars.append({"time":i*120000,"high":value,"low":value-3,"close":value-1})
        rsi=[40,45,60,50,40,45,55,43,38,35,40,44]
        signals=o.divergences(bars,rsi)
        self.assertIn("bearish_rsi_divergence",[x["type"] for x in signals])
        lowbars=[]
        vals=[103,100,96,100,105,102,94,100,103,104,102,103]
        for i,value in enumerate(vals):
            lowbars.append({"time":i*120000,"low":value,"high":value+3,"close":value+1})
        rsi2=[50,40,25,45,55,42,35,46,50,51,48,52]
        signals=o.divergences(lowbars,rsi2)
        self.assertIn("bullish_rsi_divergence",[x["type"] for x in signals])

    def test_stoch_rsi_price_divergence(self):
        bars=[]
        values=[90,91,93,92,90,91,95,92,90,89,90,91]
        for i,v in enumerate(values):
            bars.append({"time":i*120000,"high":v,"low":v-3,"close":v-1})
        k=[40,45,85,55,40,45,65,50,38,35,40,42]
        div=o.divergences(bars,k,oscillator_name="stoch_rsi")
        self.assertIn("bearish_stoch_rsi_divergence",[x["type"] for x in div])

    def test_stale_or_gapped_native_timeframe_rejected(self):
        bars=minutes(500)
        end=bars[-1]["time"]+60000
        native=[]
        last=end//1800000*1800000-1800000
        for i in range(40):
            native.append({"time":last-(39-i)*1800000,"open":100,
                           "high":101,"low":99,"close":100,"volume":2})
        with patch.object(market,"fetch_json",return_value=[
            {"t":x["time"]//1000,"o":"100","h":"101","l":"99","c":"100","sum":"200"}
            for x in native]):
            actual=market.get_native_timeframe("gate_futures",30,end)
        self.assertEqual(len(actual),40)
        self.assertTrue(all(x["time"]+1800000<=end for x in actual))
        with patch.object(market,"fetch_json",return_value=[
            {"t":x["time"]//1000,"o":"100","h":"101","l":"99","c":"100","sum":"200"}
            for x in native[:-2]+native[-1:]]):
            with self.assertRaisesRegex(ValueError,"gaps"):
                market.get_native_timeframe("gate_futures",30,end)


if __name__=="__main__":
    unittest.main()
