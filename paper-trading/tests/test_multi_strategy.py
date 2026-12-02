"""Offline 100-strategy research scanner and parallel paper-ledger tests."""
import copy
import datetime as dt
import sys
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from strategy_catalog import CATALOG, coverage_summary
from strategy_scanner import scan_strategies
from strategy_lab import (
    update_strategy_lab, MAX_HOLD_MINUTES, LAB_NOTIONAL_USDT, TRIAL_VERSION)


def bars(count=85):
    start=1796100000000
    samples=[]
    for i in range(count):
        base=3500+i*.20
        samples.append({"time":start+i*120000, "open":base,
                        "close":base+.14, "high":base+.25,
                        "low":base-.1,"volume":100+i})
    return samples

def minute_samples(series):
    last=series[-1]
    return [{"time":last["time"],"open":last["open"],
             "high":last["high"],"low":last["low"],
             "close":last["close"],"volume":last["volume"]}]

def probe_candidates(candle,count=100):
    return [
        {"strategy_id":"S"+str(i+1).zfill(3),
         "strategy_name":"Research variant "+str(i+1),
         "strategy_family":"trend", "side":"BUY", "time":candle,
         "price":3517.0,"score":.5,"reference_level":3517.0,
         "invalidation_level":3511.0}
        for i in range(count)
    ]

def dummy_scan(candidates):
    return {
        "candidates":candidates,"signal_count":len(candidates),
        "coverage":{"executable_with_current_data":92,
                    "waiting_for_verified_data":8}}
PROVENANCE={"pair":"XAUTUSDT","market_type":"linear_perpetual",
            "provider":"gate_futures"}


class StrategyCatalogTests(unittest.TestCase):
    def test_catalog_has_one_hundred_unique_rules(self):
        self.assertEqual(len(CATALOG),100)
        self.assertEqual(len({x.id for x in CATALOG}),100)
        self.assertEqual(len({x.name for x in CATALOG}),100)
        self.assertEqual(sum(x.required_data=="ohlcv" for x in CATALOG),92)
        self.assertEqual(coverage_summary()["waiting_for_verified_data"],8)

    def test_all_hundred_strategies_are_scanned_and_gated_by_real_feed(self):
        report=scan_strategies(bars(85))
        self.assertEqual(len(report["evaluations"]),100)
        self.assertEqual(
            sum(x["status"]=="DATA_UNAVAILABLE" for x in report["evaluations"]),8)
        self.assertEqual(report["coverage"]["registered"],100)
        self.assertEqual(len(report["candidates"]),report["signal_count"])
        self.assertTrue(any(x["status"]=="SIGNAL" for x in report["evaluations"]),
                        "Smooth uptrend should find at least one trend strategy")

    def test_no_synthetic_orderbook_even_when_flag_enabled(self):
        report=scan_strategies(bars(85),{"orderbook","trades"})
        x={row["strategy_id"]:row["status"] for row in report["evaluations"]}
        self.assertEqual(x["S025"],"ADAPTER_NOT_IMPLEMENTED")
        self.assertEqual(x["S026"],"ADAPTER_NOT_IMPLEMENTED")

    def test_no_future_candle_rewrite(self):
        first=scan_strategies(bars(85))
        extended=bars(85)+[{"time":bars(85)[-1]["time"]+120000,
                              "open":100,"close":10,"low":5,
                              "high":110,"volume":9999}]
        still=scan_strategies(extended[:-1])
        self.assertEqual(first["evaluations"],still["evaluations"])

    def test_invalid_chronology_fails_closed(self):
        batch=bars(85)
        batch[-1]["time"]=batch[-2]["time"]
        with self.assertRaises(ValueError):
            scan_strategies(batch)


class AggressivePaperTrialTests(unittest.TestCase):
    def test_can_open_one_hundred_parallel_paper_trials_despite_main_drawdown(self):
        series=bars(85)
        candle=series[-1]["time"]
        state={"cash":0.0, "day_start_equity":1000.0, "position":None}
        catalog=dummy_scan(probe_candidates(candle,100))
        when=candle+120000+1000
        ledger=update_strategy_lab(
            state,catalog,series,minute_samples(series),series[-1]["close"],when,PROVENANCE)
        self.assertEqual(ledger["total_opened"],100)
        self.assertEqual(ledger["day_opened"],100)
        self.assertEqual(len(ledger["open"]),100)
        self.assertEqual(state["cash"],0.0)
        self.assertEqual(ledger["version"],TRIAL_VERSION)
        self.assertEqual(ledger["total_net_usdt"],0.0)
        again=update_strategy_lab(
            state,catalog,series,minute_samples(series),series[-1]["close"],when+15000,PROVENANCE)
        self.assertEqual(again["total_opened"],100,"No duplicate entries per candle")

    def test_unavailable_spot_proxy_never_generates_trials(self):
        series=bars(85);candle=series[-1]["time"]
        book=update_strategy_lab(
            {},dummy_scan(probe_candidates(candle,5)),series,minute_samples(series),
            series[-1]["close"],candle+120000+1000,
            {"market_type":"spot_proxy","pair":"XAUTUSDT"})
        self.assertEqual(book["total_opened"],0)
        self.assertEqual(book["last_scan"]["status"],"no_verified_xaut_perpetual_feed")

    def test_no_future_minute_exit_even_when_accidentally_supplied(self):
        series=bars(85);candle=series[-1]["time"];mark=series[-1]["close"]
        state={}
        start=candle+120000+1000
        scan=dummy_scan(probe_candidates(candle,1))
        update_strategy_lab(state,scan,series,minute_samples(series),mark,start,PROVENANCE)
        entry=state["strategy_lab"]["open"]["S001"]
        late={"time":candle+120000,"open":mark,
              "high":entry["target"]+1,"low":entry["stop"]-1,
              "close":mark,"volume":200}
        update_strategy_lab(state,scan,series,[late],mark,start+1000,PROVENANCE)
        self.assertEqual(state["strategy_lab"]["total_closed"],0)
        update_strategy_lab(state,scan,series,[late],mark,
                            candle+120000+61000,PROVENANCE)
        self.assertEqual(state["strategy_lab"]["total_closed"],1)
        closed=state["strategy_lab"]["recent_closed"][-1]
        self.assertEqual(closed["reason"],"ambiguous_stop_first")
        self.assertLess(closed["net_usdt"],0)
        self.assertEqual(state["strategy_lab"]["total_opened"],1)

    def test_empty_signal_does_not_invent_a_trade(self):
        series=bars(85);when=series[-1]["time"]+120001
        ledger=update_strategy_lab({},dummy_scan([]),series,minute_samples(series),
            series[-1]["close"],when,PROVENANCE)
        self.assertEqual(ledger["total_opened"],0)


if __name__=="__main__":
    unittest.main()
