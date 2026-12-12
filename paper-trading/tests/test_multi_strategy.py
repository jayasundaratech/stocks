"""Regression suite for the ONE authorized VWAP+8/21 EMA paper strategy."""
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from strategy_scanner import STRATEGY_ID, scan_strategies, _vwap_history, _ema
from strategy_lab import (
    VERSION, _initial, _net_exit_per_unit, _close_open_trials,
    update_strategy_lab, MAX_HOLD_MINUTES, RISK_PER_TRADE)

PROVENANCE={"pair":"XAUTUSDT","market_type":"linear_perpetual",
            "provider":"gate_futures"}
BASE=int(dt.datetime(2026,12,10,0,0,tzinfo=dt.timezone.utc).timestamp()*1000)

def price_history(count=380,setup="first_touch"):
    """Full UTC session of consistent 1m/2m candles ending 12:40 UTC."""
    two=[]
    for i in range(count):
        close=3500+.05*i
        op=close-.06
        high=close+.12
        low=op-.15
        if i==190:
            high+=.15  # Independently confirmed prior breakout pivot near VWAP.
        if i==count-2 and setup=="pullback":
            close-=1.4
            high=max(op,close)+.03  # Reclaim can clear this confirmed candle high.
            low=3509.3  # Previous VWAP retest; confirmed level used at i=190.
        if i==count-1:
            if setup=="first_touch":
                low=3509.38    # First actual VWAP touch after 6h+ away.
                op=close-.1
            elif setup=="pullback":
                op=close-.45
                low=close-1.3
                high=close+.16
            elif setup=="no_touch":
                op=close-.1
        if low>min(op,close) or high<max(op,close):
            raise AssertionError("Bad candle fixture")
        two.append({"time":BASE+i*120000,"open":op,"high":high,
                    "low":low,"close":close,"volume":200.})
    minute=[]
    for bar in two:
        mid=(bar["open"]+bar["close"])/2
        minute.append({"time":bar["time"],"open":bar["open"],
                       "close":mid,"high":max(bar["open"],mid)+.01,
                       "low":bar["low"],"volume":100.})
        minute.append({"time":bar["time"]+60000,"open":mid,
                       "close":bar["close"],"high":bar["high"],
                       "low":min(mid,bar["close"])-.01,
                       "volume":100.})
    return two,minute

def scanned(series):
    two,one=series
    return scan_strategies(two,minute_bars=one)

class ScannerTests(unittest.TestCase):
    def test_single_strategy_never_100_configurations(self):
        result=scanned(price_history())
        self.assertEqual(result["coverage"]["registered"],1)
        self.assertEqual(len(result["evaluations"]),1)
        self.assertLessEqual(result["signal_count"],1)
        self.assertTrue(all(x["strategy_id"]==STRATEGY_ID for x in result["candidates"]))

    def test_first_vwap_touch_after_six_hours_with_confirmation(self):
        two,one=price_history()
        result=scan_strategies(two,minute_bars=one)
        self.assertEqual(result["signal_count"],1,result["evaluations"])
        c=result["candidates"][0]
        self.assertEqual(c["pattern"],"FIRST_VWAP_TOUCH_REJECTION")
        self.assertEqual(c["side"],"BUY")
        self.assertEqual(c["strategy_id"],STRATEGY_ID)
        self.assertEqual(sum(v is True for v in list(c["checklist"].values())[:6]),6)
        self.assertGreater(c["ema8"],c["ema21"])
        self.assertGreater(c["ema21"],c["vwap"])
        self.assertGreater(c["price"],c["vwap"])
        self.assertLess(c["invalidation_level"],c["price"])

    def test_touch_without_confirmation_never_opens_position(self):
        two,one=price_history()
        two[-1]["close"]=two[-1]["open"]-.03
        one[-1]["close"]=two[-1]["close"]
        result=scan_strategies(two,minute_bars=one)
        self.assertEqual(result["signal_count"],0)
        self.assertIn(result["evaluations"][0]["reason"],
            {"confirmation_candle_has_no_directional_rejection",
             "emas_not_cleanly_stacked_or_price_wrong_vwap_side"})

    def test_full_session_utc_origin_required(self):
        two,one=price_history()
        result=scan_strategies(two,minute_bars=one[1:])
        self.assertEqual(result["signal_count"],0)
        self.assertEqual(result["evaluations"][0]["reason"],
                         "missing_full_utc_session_history")
        result=scan_strategies(two,minute_bars=one[:-1])
        self.assertEqual(result["signal_count"],0)
        self.assertEqual(result["evaluations"][0]["reason"],
                         "missing_completed_utc_session_minute")

    def test_data_without_1m_vwap_never_signals(self):
        two,_=price_history()
        self.assertEqual(scan_strategies(two)["signal_count"],0)
        self.assertEqual(scan_strategies(two)["coverage"]["registered"],1)

    def test_first_touch_requires_180_untouched_2m_bars(self):
        two,one=price_history()
        # Force one clear VWAP touch within the last six hours.
        two[-80]["low"]=3490
        one[-160]["low"]=3490
        self.assertEqual(scan_strategies(two,minute_bars=one)["signal_count"],0)

    def test_no_touch_without_confirmation_is_not_an_entry(self):
        self.assertEqual(scanned(price_history(setup="no_touch"))["signal_count"],0)

    def test_no_future_candle_leakage(self):
        two,one=price_history()
        a=scan_strategies(two,minute_bars=one)
        extra={"time":two[-1]["time"]+120000,"open":100,
               "high":110,"low":5,"close":10,"volume":999}
        self.assertEqual(a,scan_strategies((two+[extra])[:-1],minute_bars=one))

    def test_pullback_setup_rule(self):
        two,one=price_history(setup="pullback")
        result=scan_strategies(two,minute_bars=one)
        self.assertEqual(result["signal_count"],1,result["evaluations"])
        self.assertEqual(result["candidates"][0]["pattern"],"PULLBACK_VWAP_RECLAIM")

class VirtualLedgerTests(unittest.TestCase):
    def _open(self):
        two,one=price_history()
        scan=scan_strategies(two,minute_bars=one)
        self.assertEqual(scan["signal_count"],1,scan["evaluations"])
        state={}
        end=two[-1]["time"]+120000
        lab=update_strategy_lab(state,scan,two,one,two[-1]["close"],
                                end+1000,PROVENANCE)
        self.assertEqual(lab["total_opened"],1,lab["last_scan"])
        return state,two,one,lab["open"][STRATEGY_ID],end

    def test_only_one_trade_and_exact_risk_sizing(self):
        state,two,one,trade,end=self._open()
        lab=state["strategy_lab"]
        self.assertEqual(lab["version"],VERSION)
        self.assertEqual(list(lab["open"]),[STRATEGY_ID])
        self.assertLessEqual(trade["planned_stop_risk_net_usdt"],10.0001)
        self.assertLessEqual(trade["notional_usdt"],5000.001)
        self.assertEqual(trade["planned_net_rr"],2.0)
        self.assertEqual(trade["partial_at_net_r"],1.5)
        self.assertEqual(trade["runner_at_net_r"],2.5)
        self.assertEqual(trade["max_hold_minutes"],240)
        self.assertTrue(all(trade["checklist"].values()))
        again=update_strategy_lab(state,scanned((two,one)),two,one,two[-1]["close"],
                                  end+2000,PROVENANCE)
        self.assertEqual(again["total_opened"],1)
        self.assertEqual(again["last_scan"]["status"],"duplicate_not_opened")

    def test_partial_at_1_5r_runner_at_2_5r_has_two_r_net(self):
        state,two,one,trade,end=self._open()
        original_risk=trade["planned_stop_risk_net_usdt"]
        partial={"time":end,"open":trade["entry"]+.1,
                 "low":trade["entry"],"high":trade["partial_target"]+.1,
                 "close":trade["partial_target"],"volume":200.}
        done=_close_open_trials(state["strategy_lab"],[partial],end+60001)
        self.assertEqual(done,[])
        trade=state["strategy_lab"]["open"][STRATEGY_ID]
        self.assertTrue(trade["partial_taken"])
        self.assertGreaterEqual(_net_exit_per_unit(trade["side"],trade["entry"],trade["stop"]),-1e-6)
        runner={"time":end+60000,"open":trade["partial_target"],
                "low":trade["stop"]+.1,"high":trade["target"]+.2,
                "close":trade["target"],"volume":200.}
        done=_close_open_trials(state["strategy_lab"],[runner],end+120001)
        self.assertEqual(len(done),1)
        self.assertEqual(done[0]["reason"],"runner_target_2_5R")
        self.assertAlmostEqual(done[0]["net_usdt"]/original_risk,2.,places=4)
        self.assertAlmostEqual(state["strategy_lab"]["total_net_usdt"],
                               done[0]["net_usdt"],places=5)
        self.assertEqual(state["strategy_lab"]["total_closed"],1)

    def test_stop_takes_priority_when_both_levels_hit_same_minute(self):
        state,two,one,trade,end=self._open()
        bar={"time":end,"open":trade["entry"],
             "low":trade["stop"]-.2,"high":trade["target"]+.2,
             "close":trade["entry"],"volume":200.}
        done=_close_open_trials(state["strategy_lab"],[bar],end+60001)
        self.assertEqual(len(done),1)
        self.assertEqual(done[0]["reason"],"ambiguous_stop_first")
        self.assertLess(done[0]["net_usdt"],0)

    def test_retire_all_previous_strategies_and_preserve_audit(self):
        two,one=price_history()
        scan=scan_strategies(two,minute_bars=one)
        end=two[-1]["time"]+120000
        state={"strategy_lab":{
            "version":"100_strategy_ohlcv_paper_v2_net_2r",
            "open":{"S004":{
                "strategy_id":"S004","name":"Old pattern","family":"trend",
                "side":"BUY","entry":3600.,"stop":3400.,"target":3800.,
                "quantity":.025,"opened_at_ms":end-10*60000,
                "last_checked_ms":end-10*60000,
                "signal_candle":end-12*60000,"max_hold_minutes":60}},
            "total_opened":1,"total_closed":0,"total_net_usdt":-10.,
            "day_closed":0,"recent_closed":[],"by_strategy":{"S004":{
                "name":"Old pattern","family":"trend","opened":1,
                "closed":0,"wins":0,"losses_or_flat":0,"net_usdt":0.}},
            "events":[]}}
        lab=update_strategy_lab(state,scan,two,one,two[-1]["close"],
                                end+1000,PROVENANCE)
        self.assertEqual(lab["version"],VERSION)
        self.assertNotIn("S004",lab["open"])
        self.assertNotIn("S004",lab["by_strategy"])
        self.assertEqual(lab["total_opened"],1)
        self.assertEqual(len(state["retired_strategy_labs"]),1)
        old=state["retired_strategy_labs"][0]
        self.assertEqual(old["total_closed"],1)
        self.assertEqual(old["open"],{})
        self.assertIn("S004",old["by_strategy"])
        self.assertLess(old["total_net_usdt"],-10)
        self.assertEqual(old["recent_closed"][-1]["reason"],
                         "retired_strategy_virtual_market_close")
        self.assertEqual(lab["previous_100_strategy_positions_closed"],1)

    def test_unknown_previous_version_fails_without_erasing_history(self):
        two,one=price_history()
        state={"strategy_lab":{"version":"unrecognized","open":{"old":{}}}}
        with self.assertRaisesRegex(ValueError,"Unrecognized previous strategy"):
            update_strategy_lab(state,scan_strategies(two,minute_bars=one),
                                two,one,two[-1]["close"],
                                two[-1]["time"]+120001,PROVENANCE)
        self.assertEqual(state["strategy_lab"]["version"],"unrecognized")

    def test_spot_proxy_never_retires_or_opens_trades(self):
        two,one=price_history()
        legacy={"version":"100_strategy_ohlcv_paper_v2_net_2r","open":{"S001":{}}}
        state={"strategy_lab":legacy}
        x=update_strategy_lab(state,scan_strategies(two,minute_bars=one),
          two,one,two[-1]["close"],two[-1]["time"]+120001,
          {"pair":"XAUTUSDT","market_type":"spot_proxy"})
        self.assertEqual(x["last_scan"]["status"],"wrong_futures_market")
        self.assertNotIn("retired_strategy_labs",state)

if __name__=="__main__":
    unittest.main()
