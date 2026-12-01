"""Pure offline tests: paper probes do not fabricate votes or bypass safeguards."""
import unittest

from paper_probe import select_probe
from run import fresh_state, open_paper_probe, loss_lock


class PaperProbeTests(unittest.TestCase):
    now_ms = 120000 * 200 + 120000 + 25000
    day = "2026-11-30"

    def bars(self, side):
        base = 120000 * 178
        bars = []
        for i in range(27):
            price = 100 + (0.007 * i if side == "BUY" else -0.007 * i)
            bars.append({
                "time": base + i * 120000,
                "open": price, "close": price, "high": price + 0.25,
                "low": price - 0.25, "volume": 50,
            })
        # Confirmed historical pivots on both target sides keep this fixture
        # eligible; a breakout without target-side support is now rejected.
        bars[10]["high"] = 102.6
        bars[12]["low"] = 97.4
        last = bars[-1]
        last["open"] = 100
        last["close"] = 101 if side == "BUY" else 99
        last["high"] = max(last["open"], last["close"]) + 0.06
        last["low"] = min(last["open"], last["close"]) - 0.06
        return bars

    def make_signal(self, side):
        bars = self.bars(side)
        price = bars[-1]["close"]
        pattern = "bullish_volume_breakout" if side == "BUY" else "bearish_volume_breakdown"
        review = {"last_closed_candle": bars[-1]["time"],
                  "ema9": 100.5 if side == "BUY" else 99.5,
                  "ema21": 100.1 if side == "BUY" else 99.9,
                  "candidates": [{
                      "side": side, "pattern": pattern, "price": price,
                      "invalidation_level": 100.6 if side == "BUY" else 99.4,
                      "relative_volume": 1.7}]}
        mark = price * (1.0001 if side == "BUY" else 0.9999)
        now_ms = bars[-1]["time"] + 120000 + 25000
        venue = {"market_type": "linear_perpetual", "pair": "XAUTUSDT"}
        return review, bars, mark, now_ms, venue

    def test_long_and_short_can_be_selected(self):
        for side in ("BUY", "SELL"):
            with self.subTest(side=side):
                review, bars, mark, now_ms, venue = self.make_signal(side)
                choice, reason = select_probe(fresh_state(), review, bars, mark, venue, now_ms, self.day)
                self.assertEqual(reason, "qualified_directional_paper_probe")
                self.assertEqual(choice["side"], side)

    def test_probe_opens_real_paper_position_without_fake_ai_vote(self):
        for side in ("BUY", "SELL"):
            with self.subTest(side=side):
                state = fresh_state()
                review, bars, mark, now_ms, venue = self.make_signal(side)
                choice, _ = select_probe(state, review, bars, mark, venue, now_ms, self.day)
                self.assertTrue(open_paper_probe(state, choice, mark, bars[-1]["time"] + 120000,
                                                 "2026-11-30T22:35:00+00:00"))
                self.assertEqual(state["position"]["side"], "LONG" if side == "BUY" else "SHORT")
                self.assertEqual(state["position"]["origin"], "quantitative_paper_probe")
                self.assertLessEqual(state["position"]["quantity"] * state["position"]["entry"], 5000.01)
                self.assertEqual(state["paper_probe_count_today"], 1)
                self.assertTrue(state["position"]["stop"])
                self.assertFalse(loss_lock(state, mark))

    def test_weak_volume_with_directional_confirmation(self):
        review, bars, mark, now_ms, venue = self.make_signal("BUY")
        review["candidates"][0]["relative_volume"] = 0.6
        choice, _ = select_probe(fresh_state(), review, bars, mark, venue, now_ms, self.day)
        self.assertIn("directional_candle", choice["confirmations"])

    def test_chasing_far_above_or_below_signal_is_rejected(self):
        for side in ("BUY","SELL"):
            with self.subTest(side=side):
                review,bars,mark,now_ms,venue=self.make_signal(side)
                over=bars[-1]["close"]*(1.0006 if side=="BUY" else 0.9994)
                candidate,reason=select_probe(fresh_state(),review,bars,over,venue,now_ms,self.day)
                self.assertIsNone(candidate)
                self.assertEqual(reason,"price_moved_too_far_since_signal")

    def test_rejects_same_candle_and_recent_stop_outs(self):
        review,bars,mark,now_ms,venue=self.make_signal("BUY")
        state=fresh_state()
        state["last_stop_exit"]={"at_ms":now_ms-60000,"side":"SHORT",
                                  "reason":"stop_loss"}
        candidate,reason=select_probe(state,review,bars,mark,venue,now_ms,self.day)
        self.assertIsNone(candidate)
        self.assertEqual(reason,"stop_exit_reentry_cooldown_4m")

    def test_one_confirmation_is_not_enough(self):
        review,bars,mark,now_ms,venue=self.make_signal("SELL")
        # Directional candle is true, but EMA and volume both disagree.
        review["ema9"],review["ema21"]=101,100
        review["candidates"][0]["relative_volume"]=0.5
        candidate,_=select_probe(fresh_state(),review,bars,mark,venue,now_ms,self.day)
        self.assertIsNone(candidate)

    def test_refuse_spot_unclosed_stale_and_conflicting_signals(self):
        review, bars, mark, now_ms, venue = self.make_signal("BUY")
        state = fresh_state()
        self.assertIsNone(select_probe(state, review, bars, mark,
                                       {**venue, "market_type": "spot_proxy"},
                                       now_ms, self.day)[0])
        self.assertIsNone(select_probe(state, review, bars, mark, venue,
                                       review["last_closed_candle"]+60000, self.day)[0])
        self.assertIsNone(select_probe(state, review, bars, mark, venue,
                                       now_ms+300000, self.day)[0])
        review["candidates"].append({
            "side": "SELL", "pattern": "bearish_volume_breakdown",
            "price": 101, "invalidation_level": 102,
            "relative_volume": 2.0})
        self.assertIsNone(select_probe(state, review, bars, mark, venue, now_ms, self.day)[0])

    def test_no_daily_cap_or_cooldown_but_existing_position_blocks(self):
        review, bars, mark, now_ms, venue = self.make_signal("SELL")
        state = fresh_state()
        state["paper_probe_day"] = self.day
        state["paper_probe_count_today"] = 4
        self.assertEqual(select_probe(state, review, bars, mark, venue,
                                      now_ms, self.day)[1], "qualified_directional_paper_probe")
        state["paper_probe_count_today"] = 1
        state["last_paper_probe_at_ms"] = now_ms - 60000
        self.assertEqual(select_probe(state, review, bars, mark, venue,
                                      now_ms, self.day)[1], "qualified_directional_paper_probe")
        state["last_paper_probe_at_ms"] = 0
        state["position"] = {"side": "SHORT"}
        self.assertEqual(select_probe(state, review, bars, mark, venue,
                                      now_ms, self.day)[1], "no_opposite_side_setup_confirmed")


if __name__ == "__main__":
    unittest.main()
