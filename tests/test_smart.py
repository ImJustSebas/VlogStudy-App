import datetime as dt
import os
import random
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from studyvlog.analysis import (RECENT_MIN, analyze, compare, recent_window, rhythm_finding, shrunk_mean,
                                theil_sen, trend_finding)
from studyvlog.appearance import adapt_qss
from studyvlog.stats import Stats, day_insights, range_insights
from studyvlog.storage import Store, usage_snapshot
from tests.test_core import rec

TODAY = dt.date(2026, 11, 24)


def history(days, minutes=lambda i: 60):
    return {TODAY - dt.timedelta(days=i): minutes(i) * 60 for i in range(days)}


def dataset(sessions):
    return {"sessions": sessions, "usage": {}, "rules": {}, "habits": [], "habit_log": {}, "tasks_done": 0}


class AdaptiveAnalysisTests(unittest.TestCase):
    def test_large_samples_are_fast_and_agree_with_small_ones(self):
        rng = random.Random(7)
        a = [rng.gauss(70, 10) for _ in range(20000)]
        b = [rng.gauss(60, 10) for _ in range(20000)]
        start = time.perf_counter()
        large = compare(a, b)
        self.assertLess(time.perf_counter() - start, 1.0)
        small = compare(a[:150], b[:150])
        self.assertTrue(large["clear"] and small["clear"])
        self.assertAlmostEqual(large["diff"], small["diff"], delta=3)

    def test_small_groups_are_pulled_towards_the_average(self):
        lucky, steady = [95, 95, 95], [85] * 40
        self.assertLess(shrunk_mean(lucky, 70), shrunk_mean(steady, 70))

    def test_recent_window_only_with_enough_history(self):
        start = dt.datetime(2026, 11, 24, 9)
        few = [{"start": start - dt.timedelta(days=30 * i)} for i in range(10)]
        self.assertEqual(recent_window(few), (few, False))
        many = [{"start": start - dt.timedelta(days=i)} for i in range(RECENT_MIN * 5)]
        kept, trimmed = recent_window(many)
        self.assertTrue(trimmed)
        self.assertLess(len(kept), len(many))

    def test_trend_adapts_to_history_length(self):
        self.assertFalse(trend_finding(history(5), TODAY)["ready"])
        self.assertIn("pronto", trend_finding(history(20), TODAY)["text"])
        rising = history(84, lambda i: 120 - i)
        self.assertIn("sube", trend_finding(rising, TODAY)["text"])
        self.assertIn("estable", trend_finding(history(84), TODAY)["text"])
        self.assertIsNone(trend_finding({}, TODAY))

    def test_theil_sen_ignores_an_outlier(self):
        self.assertAlmostEqual(theil_sen([10, 11, 12, 500, 14, 15, 16]), 1, delta=0.5)

    def test_goal_suggestion(self):
        self.assertFalse(rhythm_finding(history(2), TODAY, 7200)["ready"])
        self.assertIn("alcanzable", rhythm_finding(history(20, lambda i: 40), TODAY, 14400)["text"])
        self.assertIn("subirla", rhythm_finding(history(20, lambda i: 180), TODAY, 3600)["text"])
        self.assertIn("encajaría", rhythm_finding(history(20), TODAY, 0)["text"])

    def test_first_sessions_report_progress_instead_of_conclusions(self):
        result = analyze(dataset([rec(TODAY, 9, 0, 30)]), today=TODAY)
        pending = [f for f in result["findings"] if not f["ready"]]
        self.assertTrue(pending)
        self.assertTrue(all(0 <= f.get("progress", 0) <= 1 for f in pending))

    def test_insights_do_not_compare_without_history(self):
        stats = Stats([rec(TODAY - dt.timedelta(days=1), 9, 0, 10), rec(TODAY, 9, 0, 60)])
        text = " ".join(day_insights(stats, TODAY, TODAY, 0))
        self.assertNotIn("promedio", text)
        self.assertIn("empezando", text)
        week = stats.range_report(TODAY - dt.timedelta(days=6), TODAY, TODAY)
        text = " ".join(range_insights(stats, "week", week, None, TODAY, 0, None))
        self.assertIn("de la semana", text)
        self.assertNotIn("más fuerte", text)


class UsageCacheTests(unittest.TestCase):
    def test_live_session_is_added_and_finished_data_is_remembered(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Store(folder)
            try:
                done = store.add_session(rec(TODAY, 9, 0, 30, "m1"))
                row = {"app": "code.exe", "name": "Code", "site": None, "kind": None, "phase": "work", "track": None,
                       "start": "2026-11-24T09:00:00", "secs": 100}
                store.add_usage(dict(row, session_id=done["id"]))
                self.assertEqual(sum(r["secs"] for r in store.usage_summary()), 100)
                live = store.add_usage(dict(row, session_id="live", secs=0))
                store.update_usage(live, 40)
                session = ("live", "m2")
                self.assertEqual(sum(r["secs"] for r in store.usage_summary(live_session=session)), 140)
                only = store.usage_summary(subject="m2", live_session=session)
                self.assertEqual(sum(r["secs"] for r in only), 40)
                self.assertEqual(usage_snapshot(store.db_path), store.usage_summary())
                store.delete_session(done["id"])
                self.assertEqual(store.usage_summary(), [])
            finally:
                store.close()


class AppearanceTests(unittest.TestCase):
    def test_only_dark_backgrounds_turn_black(self):
        qss = "QWidget{background-color: rgb(43, 43, 43); color: rgb(43, 43, 43)}"
        dark = adapt_qss(":/qfluentwidgets/qss/dark/dialog.qss", qss)
        self.assertIn("background-color: rgb(0, 0, 0)", dark)
        self.assertIn("color: rgb(43, 43, 43)}", dark)
        self.assertEqual(adapt_qss(":/qfluentwidgets/qss/light/dialog.qss", qss), qss)


if __name__ == "__main__":
    unittest.main()
