"""Offline multi-provider, freshness, provenance and market analytics checks."""
import datetime as dt
import importlib.util
import pathlib
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location("data_sources",pathlib.Path(__file__).with_name("market_data.py"))
market=importlib.util.module_from_spec(spec)
spec.loader.exec_module(market)

NOW=dt.datetime(2026,11,30,12,0,tzinfo=dt.timezone.utc)
START=int(NOW.timestamp()*1000)-100*60000
def bars(price=4000):
    return [{"time": START+i*60000, "open":price, "high":price+2,
             "low":price-2, "close":price, "volume":10} for i in range(100)]

class MarketDataTests(unittest.TestCase):
    def test_451_fallback_to_confirmed_xaut_perpetual(self):
        def broken():
            raise ValueError("HTTP 451")
        with patch.object(market,"PROVIDERS",[
            ("binance","linear_perpetual",broken),
            ("bybit","linear_perpetual",lambda:bars())]):
            result,evidence=market.get_verified_minutes(NOW)
        self.assertEqual(len(result),100)
        self.assertEqual(evidence["provider"],"bybit")
        self.assertEqual(evidence["market_type"],"linear_perpetual")
        self.assertIn("binance",evidence["fallback_errors"])

    def test_no_false_fallback_on_wrong_market_symbol(self):
        with patch.object(market,"PROVIDERS",[("bybit","linear_perpetual",lambda:[])]):
            with self.assertRaises(RuntimeError):
                market.get_verified_minutes(NOW)

    def test_cross_market_disagreement_fail_closed(self):
        with patch.object(market,"PROVIDERS",[
            ("bybit","linear_perpetual",lambda:bars(4000)),
            ("gate_futures","linear_perpetual",lambda:bars(4200))]):
            with self.assertRaisesRegex(RuntimeError,"Conflicting"):
                market.get_verified_minutes(NOW)

    def test_stale_last_candle_rejected(self):
        old=bars()
        for b in old:
            b["time"]-=12*60000
        with self.assertRaisesRegex(ValueError,"Stale"):
            market.normalize(old,int(NOW.timestamp()*1000))

    def test_malformed_ohlcv_rejected(self):
        with self.assertRaises(ValueError):
            market._bar(60000, 100, 90, 95, 96, 1)

    def test_market_analytics(self):
        metrics=market.summarize_market(bars())
        self.assertEqual(metrics["rule_based_regime"],"range_or_undetermined")
        self.assertEqual(metrics["returns_pct"]["15m"],0.0)
        self.assertEqual(metrics["breakout"],"inside_prior_range")

    def test_bybit_schema_and_reverse_order(self):
        sample={"retCode":0,"result":{"list":[["1700000060000","100","104","99","103","5","515"],["1700000000000","99","101","98","100","8","800"]]}}
        with patch.object(market,"fetch_json",return_value=sample):
            candles=market.bybit()
        self.assertEqual(candles[0]["close"],103)

    def test_gate_futures_format(self):
        sample=[{"t":1700000040,"o":"100","h":"104","l":"98","c":"102","sum":"2040","v":"20"}]
        with patch.object(market,"fetch_json",return_value=sample):
            rows=market.gate_futures()
        self.assertEqual(rows[0]["volume"],20)

if __name__=="__main__":
    unittest.main()
