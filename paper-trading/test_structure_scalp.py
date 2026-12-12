"""Regression tests for independent, no-indicator gold price structure paper strategy."""
import unittest
from structure_scalp import aggregate, pivots, trend, scan, initial, update

class StructureScalpTests(unittest.TestCase):
    def minutes(self,n=1200):
        start=1764000000000
        start=start//3600000*3600000
        return [{"time":start+i*60000,"open":100.,"high":100.1,
                 "low":99.9,"close":100.,"volume":1.} for i in range(n)]

    def test_aggregate_discards_incomplete_windows(self):
        bars=self.minutes(62)
        self.assertEqual(len(aggregate(bars,60)),1)
        self.assertEqual(len(aggregate(bars,15)),4)
        self.assertEqual(len(aggregate(bars,2)),31)

    def test_aggregate_rejects_gap(self):
        bars=self.minutes(120)
        bars.pop(8)
        self.assertEqual(len(aggregate(bars,60)),1)

    def test_flat_price_never_trades(self):
        bars=self.minutes()
        result=scan(bars)
        self.assertEqual(result["status"],"NO_SIGNAL")
        self.assertEqual(result["reason"],"h1_m15_not_aligned")

    def test_bad_market_never_creates_position(self):
        state={}
        bars=self.minutes()
        result=update(state,bars,100.,bars[-1]["time"]+60000,
                      {"market_type":"spot_proxy","pair":"XAUTUSDT"})
        self.assertEqual(result["total_opened"],0)
        self.assertFalse(result["open"])

    def test_independent_ledger_preserves_vwap(self):
        state={"strategy_lab":{"version":"vwap_ema8_21_only_v1","total_net_usdt":12.3}}
        bars=self.minutes()
        before=state["strategy_lab"].copy()
        update(state,bars,100.,bars[-1]["time"]+60000,
               {"market_type":"linear_perpetual","pair":"XAUTUSDT"})
        self.assertEqual(state["strategy_lab"],before)
        self.assertIn("structure_scalp_lab",state)

    def test_no_future_pivot(self):
        bars=[{"high":v,"low":v-2,"close":v-1} for v in (3,4,7,5,3)]
        self.assertEqual(pivots(bars)[0],[(2,7)])
        self.assertEqual(pivots(bars[:4])[0],[])

if __name__=="__main__":
    unittest.main()
