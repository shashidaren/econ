"""Offline tests for the gold Breakout Confirmation Checklist (Rules A, B, C)."""
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dashboard"))
import breakout
import drawdown
import render

NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)


def _days(values, start=date(2026, 9, 1)):
    """Consecutive ISO-dated rows for a list of values."""
    return [((start + timedelta(days=i)).isoformat(), v) for i, v in enumerate(values)]


def _backdrop(tw, hw, mx=0, expected=5):
    avail = tw + hw + mx
    return {"counts": {"tailwind": tw, "headwind": hw, "mixed": mx,
                       "missing": expected - avail, "available": avail,
                       "expected": expected}}


class SlopeTest(unittest.TestCase):
    def test_slope_matches_exact_linear_trend(self):
        self.assertAlmostEqual(breakout.slope_per_session([1, 2, 3, 4]), 1.0)
        self.assertAlmostEqual(breakout.slope_per_session([5, 4, 3]), -1.0)
        self.assertAlmostEqual(breakout.slope_per_session([2, 2, 2]), 0.0)

    def test_slope_needs_two_points(self):
        self.assertIsNone(breakout.slope_per_session([1.0]))
        self.assertIsNone(breakout.slope_per_session([]))

    def test_clean_series_drops_bad_rows_and_sorts(self):
        rows = [("2026-01-03", 3.0), ("2026-01-01", None), ("bad", 9),
                ("2026-01-02", float("nan")), ("2026-01-02", 2.0), ("2026-01-04", "x")]
        self.assertEqual(breakout.clean_series(rows),
                         [("2026-01-02", 2.0), ("2026-01-03", 3.0)])


class RuleATest(unittest.TestCase):
    def test_composite_is_net_signal_share(self):
        comp = breakout.composite_from_backdrop(_backdrop(tw=4, hw=1, mx=0))
        self.assertEqual(comp["score"], 60.0)

    def test_composite_needs_three_loaded_channels(self):
        comp = breakout.composite_from_backdrop(_backdrop(tw=2, hw=0, mx=0))
        self.assertIsNone(comp["score"])
        self.assertEqual(breakout.rule_a(comp)["status"], "unavailable")

    def test_user_example_minus_five_fails_with_swing(self):
        # Net -1 of 20 channels x 100 = -5 (matches the -5.00 example).
        comp = breakout.composite_from_backdrop(
            {"counts": {"tailwind": 9, "headwind": 10, "mixed": 1, "available": 20,
                        "expected": 20}})
        rule = breakout.rule_a(comp)
        self.assertEqual(comp["score"], -5.0)
        self.assertEqual(rule["status"], "fail")
        self.assertIn("+40.00-point swing", rule["detail"])

    def test_threshold_is_inclusive(self):
        comp = {"score": 35.0}
        self.assertEqual(breakout.rule_a(comp)["status"], "pass")
        self.assertEqual(breakout.rule_a({"score": 34.99})["status"], "fail")


class RuleBTest(unittest.TestCase):
    def _falling(self, start, step, n=20):
        return _days([start + step * i for i in range(n)])

    def test_tips_falling_alone_passes(self):
        rule = breakout.rule_b(self._falling(2.9, -0.01), self._falling(120, 0.05))
        self.assertEqual(rule["status"], "pass")
        self.assertTrue(rule["value"]["tips_falling"])
        self.assertFalse(rule["value"]["usd_downtrend"])

    def test_usd_downtrend_alone_passes(self):
        rule = breakout.rule_b(self._falling(2.9, 0.01), self._falling(121, -0.1))
        self.assertEqual(rule["status"], "pass")

    def test_both_rising_fails(self):
        rule = breakout.rule_b(self._falling(2.8, 0.01), self._falling(120, 0.1))
        self.assertEqual(rule["status"], "fail")

    def test_short_history_is_unavailable(self):
        rule = breakout.rule_b(_days([2.9] * 19), _days([120.0] * 19))
        self.assertEqual(rule["status"], "unavailable")

    def test_one_failing_leg_with_missing_other_is_not_a_fail(self):
        rule = breakout.rule_b(self._falling(2.8, 0.01), [])
        self.assertEqual(rule["status"], "unavailable")

    def test_uses_only_the_latest_twenty_sessions(self):
        # Old falling history must not leak into a rising 20-session window.
        series = _days([5.0 - i * 0.1 for i in range(30)] + [2.0 + i * 0.01 for i in range(20)])
        rule = breakout.rule_b(series, [])
        self.assertGreater(rule["value"]["tips_slope_20d"], 0)


class RuleCTest(unittest.TestCase):
    def _closes(self, recent, base=3700.0):
        # 20 range sessions topping out at `base`, then the test closes.
        range_part = [base - 20 + i for i in range(20)]  # max = base - 1
        return _days(range_part + recent)

    def test_trigger_is_ceiling_plus_one_and_a_half_percent(self):
        closes = self._closes([3800, 3800, 3800], base=3785.0)
        zone = breakout.consolidation(closes)
        self.assertEqual(zone["ceiling"], 3784.0)  # highest range close
        self.assertAlmostEqual(zone["trigger"], 3784.0 * 1.015)

    def test_three_closes_above_trigger_passes(self):
        closes = self._closes([3850, 3860, 3870])
        rule = breakout.rule_c(closes)
        self.assertEqual(rule["status"], "pass")
        self.assertEqual(rule["value"]["streak_above_trigger"], 3)

    def test_two_of_three_fails(self):
        closes = self._closes([3850, 3700, 3860])
        rule = breakout.rule_c(closes)
        self.assertEqual(rule["status"], "fail")
        self.assertEqual(rule["value"]["streak_above_trigger"], 1)

    def test_breakout_closes_do_not_define_their_own_ceiling(self):
        closes = self._closes([3900, 3900, 3900])
        zone = breakout.consolidation(closes)
        self.assertLess(zone["ceiling"], 3900)

    def test_not_enough_history_is_unavailable(self):
        rule = breakout.rule_c(_days([3800.0] * 22))
        self.assertEqual(rule["status"], "unavailable")


class BuildBreakoutTest(unittest.TestCase):
    def _gold_range_then(self, recent):
        values = [3700 - 20 + i for i in range(20)] + recent
        return _days(values)

    def test_user_style_zero_of_three(self):
        # Composite negative, TIPS and USD both rising, gold below the trigger.
        tips = _days([2.85 + 0.002 * i for i in range(30)])
        usd = _days([104.0 + 0.05 * i for i in range(30)])
        view = breakout.build_breakout(
            real_yield=tips, usd_index=usd,
            gold_closes=self._gold_range_then([3620, 3640, 3650]),
            metals_backdrop=_backdrop(tw=9, hw=10, mx=1, expected=20),
            now=NOW)
        self.assertEqual(view["headline"], "0 of 3 Rules Passed")
        self.assertEqual([r["status"] for r in view["rules"]], ["fail", "fail", "fail"])
        self.assertEqual(view["positioning"]["bias"], "Avoid chasing momentum")
        self.assertEqual(view["reference"]["gold_close"], 3650.0)
        levels = {lvl["id"]: lvl for lvl in view["levels"]}
        self.assertEqual(levels["floor"]["price"], 3680.0)   # lowest range close
        self.assertEqual(levels["ceiling"]["price"], 3699.0)  # highest range close
        self.assertAlmostEqual(levels["trigger"]["price"], 3699.0 * 1.015, places=2)

    def test_all_three_pass_confirms(self):
        tips = _days([2.9 - 0.01 * i for i in range(30)])
        usd = _days([105.0 - 0.1 * i for i in range(30)])
        view = breakout.build_breakout(
            real_yield=tips, usd_index=usd,
            gold_closes=self._gold_range_then([3900, 3910, 3920]),
            metals_backdrop=_backdrop(tw=5, hw=0),
            now=NOW)
        self.assertEqual(view["passed"], 3)
        self.assertEqual(view["positioning"]["bias"], "Breakout confirmed")

    def test_macro_pass_waits_for_trigger(self):
        tips = _days([2.9 - 0.01 * i for i in range(30)])
        usd = _days([105.0 - 0.1 * i for i in range(30)])
        view = breakout.build_breakout(
            real_yield=tips, usd_index=usd,
            gold_closes=self._gold_range_then([3650, 3660, 3670]),
            metals_backdrop=_backdrop(tw=5, hw=0),
            now=NOW)
        self.assertEqual(view["passed"], 2)
        self.assertEqual(view["positioning"]["bias"], "Wait for the trigger")

    def test_empty_inputs_are_waiting_not_crashing(self):
        view = breakout.build_breakout(real_yield=None, usd_index=None,
                                       gold_closes=None, metals_backdrop=None, now=NOW)
        self.assertEqual(view["status"], "waiting")
        self.assertEqual(view["passed"], 0)
        self.assertEqual(view["levels"], [])
        self.assertIsNone(view["reference"]["gold_close"])


class DrawdownRecentClosesTest(unittest.TestCase):
    def test_from_history_keeps_last_sixty_closes_oldest_first(self):
        today = date(2026, 12, 5)
        rows = [((today - timedelta(days=99 - i)).isoformat(), 3000.0 + i)
                for i in range(100)]
        item = drawdown.from_history("Gold", rows, "test", today=today)
        self.assertEqual(len(item["recent_closes"]), drawdown.RECENT_CLOSES_KEPT)
        self.assertEqual(item["recent_closes"][-1], [today.isoformat(), 3099.0])
        self.assertEqual(item["recent_closes"][0][1], 3040.0)


class BreakoutPageTest(unittest.TestCase):
    def test_page_renders_headline_rules_and_tab(self):
        view = breakout.build_breakout(real_yield=None, usd_index=None,
                                       gold_closes=None, metals_backdrop=None, now=NOW)
        html = render.build_breakout_page(view, demo=True, refresh=300)
        self.assertIn("0 of 3 Rules Passed", html)
        self.assertEqual(html.count('class="bo-rule"'), 3)
        self.assertIn('href="/breakout"', html)
        self.assertIn("DEMO MODE", html)
        self.assertIn("Waiting for gold daily closes", html)

    def test_page_escapes_untrusted_text(self):
        view = {"headline": "<script>x</script>", "rules": [
            {"id": "A", "title": "<b>", "requirement": "r", "status": "weird",
             "detail": "<img src=x>"}]}
        html = render.build_breakout_page(view, refresh=300)
        self.assertNotIn("<script>x</script>", html)
        self.assertNotIn("<img src=x>", html)


if __name__ == "__main__":
    unittest.main()
