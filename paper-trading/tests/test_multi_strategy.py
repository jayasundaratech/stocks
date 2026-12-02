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
    update_strategy_lab, MAX_HOLD_MINUTES, LEGACY_HOLD_MINUTES,
    NET_REWARD_RISK_TARGET, LAB_NOTIONAL_USDT, TRIAL_VERSION,
    PREVIOUS_TRIAL_VERSION, _target_for_net_rr, _net_exit_per_unit,
    _close_open_trials, _initial)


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
        "coverage":{"executable_with_current_data":91,
                    "waiting_for_verified_data":9}}
PROVENANCE={"pair":"XAUTUSDT","market_type":"linear_perpetual",
            "provider":"gate_futures"}


class StrategyCatalogTests(unittest.TestCase):
    def test_catalog_has_one_hundred_unique_rules(self):
        self.assertEqual(len(CATALOG),100)
        self.assertEqual(len({x.id for x in CATALOG}),100)
        self.assertEqual(len({x.name for x in CATALOG}),100)
        self.assertEqual(sum(x.required_data=="ohlcv" for x in CATALOG),91)
        self.assertEqual(coverage_summary()["waiting_for_verified_data"],9)

    def test_all_hundred_strategies_are_scanned_and_gated_by_real_feed(self):
        report=scan_strategies(bars(85))
        self.assertEqual(len(report["evaluations"]),100)
        self.assertEqual(
            sum(x["status"]=="DATA_UNAVAILABLE" for x in report["evaluations"]),9)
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
        self.assertEqual(MAX_HOLD_MINUTES,60)
        for trade in ledger["open"].values():
            self.assertEqual(trade["policy_version"],"net_2r_hold_60m")
            self.assertEqual(trade["max_hold_minutes"],60)
            self.assertEqual(trade["planned_net_rr"],2.0)
            loss=-_net_exit_per_unit(trade["side"],trade["entry"],trade["stop"])
            reward=_net_exit_per_unit(trade["side"],trade["entry"],trade["target"])
            self.assertGreater(loss,0)
            self.assertGreaterEqual(reward,2*loss-1e-7)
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

    def test_net_two_r_target_after_fees_and_slippage_in_both_directions(self):
        self.assertEqual(NET_REWARD_RISK_TARGET,2.0)
        for side,entry,stop in (
                ("BUY",3500.7,3493.0),("SELL",3499.3,3507.0)):
            target=_target_for_net_rr(side,entry,stop)
            self.assertIsNotNone(target)
            loss=-_net_exit_per_unit(side,entry,stop)
            reward=_net_exit_per_unit(side,entry,target)
            self.assertGreater(loss,0)
            self.assertGreaterEqual(reward/loss,1.999999)
            self.assertLess(reward/loss,2.00001)
            self.assertTrue(target>entry if side=="BUY" else target<entry)
        self.assertIsNone(_target_for_net_rr("BUY",3500,3501))
        self.assertIsNone(_target_for_net_rr("SELL",3500,3499))

    def test_60_minute_limit_does_not_close_at_old_12_minute_timeout(self):
        series=bars(85)
        candle=series[-1]["time"];mark=series[-1]["close"]
        state={}
        update_strategy_lab(
            state,dummy_scan(probe_candidates(candle,1)),series,
            minute_samples(series),mark,candle+120001,PROVENANCE)
        lab=state["strategy_lab"]
        trial=lab["open"]["S001"]
        mid=(trial["entry"]+trial["stop"])/2
        # No target or stop touched. The old hard 12m exit must not fire.
        early={"time":trial["opened_at_ms"]+14*60000,
               "open":mid,"high":trial["entry"]+.001,
               "low":trial["entry"]-.001,"close":mid,"volume":100}
        result=_close_open_trials(lab,[early],early["time"]+60001)
        self.assertFalse(result)
        self.assertEqual(len(lab["open"]),1)
        # At the new 60-minute limit, remaining unfilled trials time out.
        late={"time":trial["opened_at_ms"]+59*60000,
              "open":mid,"high":trial["entry"]+.001,
              "low":trial["entry"]-.001,"close":mid,"volume":100}
        finished=_close_open_trials(lab,[late],late["time"]+60001)
        self.assertEqual(len(finished),1)
        self.assertEqual(finished[0]["reason"],"time_exit")
        self.assertEqual(finished[0]["max_hold_minutes"],60)
        self.assertEqual(finished[0]["planned_net_rr"],2.0)

    def test_migrate_surviving_legacy_positions_without_rewriting_results(self):
        series=bars(85)
        candle=series[-1]["time"];mark=series[-1]["close"]
        state={}
        update_strategy_lab(
            state,dummy_scan(probe_candidates(candle,1)),series,
            minute_samples(series),mark,candle+120001,PROVENANCE)
        lab=state["strategy_lab"];t=lab["open"]["S001"]
        old_target=mark+5.0
        t["target"]=old_target
        for key in ("policy_version","max_hold_minutes","planned_net_rr"):
            t.pop(key)
        lab["version"]=PREVIOUS_TRIAL_VERSION
        lab["total_net_usdt"]=-12.3456
        old_stats=lab["by_strategy"]["S001"].copy()
        old_hold=LEGACY_HOLD_MINUTES
        self.assertEqual(old_hold,12)
        result=update_strategy_lab(
            state,dummy_scan(probe_candidates(candle,1)),series,
            minute_samples(series),mark,candle+120002,PROVENANCE)
        survivor=result["open"]["S001"]
        self.assertEqual(result["version"],TRIAL_VERSION)
        self.assertEqual(result["upgraded_from_version"],PREVIOUS_TRIAL_VERSION)
        self.assertEqual(survivor["original_target_before_upgrade"],old_target)
        self.assertEqual(survivor["original_max_hold_minutes"],12)
        self.assertEqual(survivor["max_hold_minutes"],60)
        self.assertEqual(survivor["planned_net_rr"],2.0)
        self.assertEqual(result["total_net_usdt"],-12.3456)
        self.assertEqual(result["by_strategy"]["S001"],old_stats)
        self.assertEqual(result["rr_migration"]["surviving_trades_retargeted"],1)
        self.assertNotEqual(survivor["target"],old_target)
        again=update_strategy_lab(
            state,dummy_scan(probe_candidates(candle,1)),series,
            minute_samples(series),mark,candle+120003,PROVENANCE)
        self.assertEqual(again["rr_migration"]["surviving_trades_retargeted"],1)

    def test_existing_legacy_target_hit_is_closed_before_upgrade(self):
        series=bars(85)
        candle=series[-1]["time"];mark=series[-1]["close"]
        state={"strategy_lab":_initial()}
        lab=state["strategy_lab"]
        old_entry=mark
        old_target=mark+1.0
        lab["version"]=PREVIOUS_TRIAL_VERSION
        lab["open"]={"S001":{
            "strategy_id":"S001","name":"Legacy","family":"trend",
            "side":"BUY","entry":old_entry,"stop":mark-5.0,
            "target":old_target,"quantity":.02,
            "opened_at_ms":candle-120000,"last_checked_ms":candle-120000,
            "signal_candle":candle-240000}}
        hit={"time":candle-60000,"open":mark,
             "high":old_target+.05,"low":mark-.05,"close":old_target,"volume":10}
        updated=update_strategy_lab(
            state,dummy_scan([]),series,[hit],mark,candle+120001,PROVENANCE)
        self.assertEqual(updated["total_closed"],1)
        self.assertEqual(updated["recent_closed"][0]["reason"],"target")
        self.assertEqual(updated["recent_closed"][0]["target"],old_target)
        self.assertEqual(updated["recent_closed"][0]["policy_version"],"legacy_net_rr_unspecified")
        self.assertFalse(updated["open"])
        self.assertEqual(updated["version"],TRIAL_VERSION)

    def test_empty_signal_does_not_invent_a_trade(self):
        series=bars(85);when=series[-1]["time"]+120001
        ledger=update_strategy_lab({},dummy_scan([]),series,minute_samples(series),
            series[-1]["close"],when,PROVENANCE)
        self.assertEqual(ledger["total_opened"],0)


if __name__=="__main__":
    unittest.main()
