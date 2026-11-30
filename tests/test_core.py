import datetime as dt
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from studyvlog.stats import Stats, habits_for_day, habits_for_range, day_insights
from studyvlog.storage import Store
from studyvlog.timeengine import StudyEngine, manual_record


class FakeTime:
    def __init__(self):
        self.m = 1000.0
        self.w = dt.datetime(2026, 11, 24, 9, 0, 0)

    def clock(self):
        return self.m

    def wall(self):
        return self.w

    def advance(self, s):
        self.m += s
        self.w += dt.timedelta(seconds=s)


def run(ft, e, s):
    events = []
    while s > 0:
        step = min(s, 30)
        ft.advance(step)
        events += e.tick()
        s -= step
    return events


def make(ft=None):
    ft = ft or FakeTime()
    return ft, StudyEngine(clock=ft.clock, wall=ft.wall)


class EngineTests(unittest.TestCase):
    def test_pomodoro_full(self):
        ft, e = make()
        e.start("pomodoro", {"id": "m1", "name": "Mate", "color": "#fff"},
                {"work": 25, "break": 5, "cycles": 2})
        self.assertEqual([k for k, _ in e.phases], ["work", "break", "work"])
        self.assertEqual(run(ft, e, 25 * 60), ["phase_change"])
        self.assertEqual(e.status, "break")
        self.assertEqual(run(ft, e, 5 * 60), ["phase_change"])
        self.assertEqual(run(ft, e, 25 * 60), ["finished"])
        rec = e.take_result()
        self.assertEqual(rec["seconds"], 50 * 60)
        self.assertEqual(rec["break_seconds"], 300)
        self.assertEqual(len(rec["segments"]), 2)
        self.assertTrue(rec["completed"])
        self.assertEqual(rec["start"], "2026-11-24T09:00:00")
        self.assertEqual(rec["end"], "2026-11-24T09:55:00")

    def test_suspend_does_not_count(self):
        ft, e = make()
        e.start("stopwatch", None, {})
        run(ft, e, 120)
        ft.advance(3600)
        self.assertEqual(e.tick(), ["suspended"])
        self.assertTrue(e.paused)
        rec = e.finish()
        self.assertEqual(rec["seconds"], 120)
        self.assertEqual(rec["pauses"][0][1:], [3600, "suspend", "work"])

    def test_idle_discounts_time(self):
        ft, e = make()
        e.start("timer", None, {"hours": 1, "minutes": 0})
        run(ft, e, 900)
        self.assertEqual(e.idle_pause(600), 600)
        self.assertEqual(e.study_secs(), 300)
        self.assertEqual(e.remaining(), 3300)
        run(ft, e, 60)
        e.resume()
        rec = e.finish()
        self.assertEqual(rec["idle_removed_seconds"], 600)
        self.assertEqual(rec["pauses"][0][1:3], [660, "idle"])

    def test_idle_everything_then_finish(self):
        ft, e = make()
        e.start("stopwatch", None, {})
        run(ft, e, 600)
        e.idle_pause(600)
        rec = e.finish()
        self.assertEqual((rec["seconds"], rec["segments"]), (0, []))

    def test_extended_break_is_recorded(self):
        ft, e = make()
        e.start("pomodoro", None, {"work": 10, "break": 5, "cycles": 2})
        run(ft, e, 660)
        e.pause()
        ft.advance(3600)
        e.resume()
        run(ft, e, 840)
        rec = e.take_result()
        self.assertEqual(rec["seconds"], 1200)
        stats = Stats([rec])
        day = stats.day_report(dt.date(2026, 11, 24))
        self.assertEqual(day["pause_break"], 3600)
        self.assertLess(day["efficiency"], 0.3)

    def test_clock_change_is_flagged(self):
        ft, e = make()
        e.start("stopwatch", None, {})
        ft.advance(10)
        ft.w -= dt.timedelta(days=1)
        e.tick()
        self.assertEqual(e.finish()["flags"], ["clock"])

    def test_timer_and_pause(self):
        ft, e = make()
        e.start("timer", None, {"hours": 1, "minutes": 0})
        run(ft, e, 600)
        e.pause()
        ft.advance(1800)
        e.tick()
        self.assertAlmostEqual(e.study_secs(), 600)
        e.resume()
        self.assertEqual(run(ft, e, 3000), ["finished"])
        rec = e.take_result()
        self.assertEqual(rec["seconds"], 3600)
        self.assertEqual(len(rec["segments"]), 2)

    def test_stopwatch_finish(self):
        ft, e = make()
        e.start("stopwatch", None, {})
        run(ft, e, 125)
        rec = e.finish()
        self.assertEqual(rec["seconds"], 125)
        self.assertFalse(rec["completed"])
        self.assertEqual(e.status, "idle")

    def test_skip_break_and_manual_next(self):
        ft, e = make()
        e.start("pomodoro", None, {"work": 10, "break": 5, "cycles": 2}, auto_next=False)
        self.assertEqual(run(ft, e, 600), ["phase_change"])
        self.assertTrue(e.paused)
        ft.advance(100)
        e.tick()
        self.assertEqual(e.break_secs, 0)
        e.resume()
        e.skip()
        self.assertEqual(e.status, "work")
        self.assertTrue(e.paused)
        e.resume()
        self.assertEqual(run(ft, e, 600), ["finished"])

    def test_provisional_does_not_mutate(self):
        ft, e = make()
        e.start("stopwatch", None, {})
        run(ft, e, 90)
        rec = e.provisional_record()
        self.assertEqual(rec["seconds"], 90)
        run(ft, e, 30)
        self.assertEqual(e.finish()["seconds"], 120)

    def test_finish_event_is_not_swallowed(self):
        ft, e = make()
        e.start("timer", None, {"hours": 0, "minutes": 1})
        run(ft, e, 30)
        ft.advance(31)
        e.provisional_record()
        self.assertEqual(e.tick(), ["finished"])
        e.start("timer", None, {"hours": 0, "minutes": 1})
        ft.advance(60)
        self.assertEqual(e.pause(), ["finished"])

    def test_invalid(self):
        _, e = make()
        with self.assertRaises(ValueError):
            e.start("timer", None, {"hours": 0, "minutes": 0})
        with self.assertRaises(ValueError):
            e.start("pomodoro", None, {"work": 0, "break": 5, "cycles": 1})


def rec(day, hh, mm, minutes, subj="m1"):
    r = manual_record({"id": subj, "name": subj, "color": "#000"},
                      dt.datetime.combine(day, dt.time(hh, mm)), minutes)
    r["mode"] = "stopwatch"
    return r


class StatsTests(unittest.TestCase):
    def test_day_report(self):
        d = dt.date(2026, 11, 24)
        s = Stats([rec(d, 9, 0, 60), rec(d, 10, 0, 30), rec(d, 14, 0, 30)])
        r = s.day_report(d)
        self.assertEqual(r["total"], 7200)
        self.assertEqual(r["first"].hour, 9)
        self.assertEqual(r["last"].hour, 14)
        self.assertEqual(r["span"], 5.5 * 3600)
        self.assertEqual(r["longest"], 5400)
        self.assertEqual(r["sessions"], 3)
        self.assertEqual(r["by_hour"][9], 3600)
        self.assertEqual(r["by_hour"][10], 1800)
        self.assertAlmostEqual(r["efficiency"], 1.0)

    def test_midnight_split(self):
        d = dt.date(2026, 11, 24)
        s = Stats([rec(d, 23, 30, 60)])
        self.assertEqual(s.total(d), 1800)
        self.assertEqual(s.total(d + dt.timedelta(days=1)), 1800)

    def test_subject_filter_and_range(self):
        d = dt.date(2026, 11, 24)
        sess = [rec(d, 9, 0, 60, "a"), rec(d - dt.timedelta(days=1), 9, 0, 120, "b")]
        s = Stats(sess, subject="a")
        self.assertEqual(s.total(d), 3600)
        self.assertEqual(s.total(d - dt.timedelta(days=1)), 0)
        full = Stats(sess)
        rep = full.range_report(d - dt.timedelta(days=6), d, today=d)
        self.assertEqual(rep["total"], 3 * 3600)
        self.assertEqual(rep["active_days"], 2)
        self.assertEqual(rep["best_day"][1], 7200)
        self.assertEqual(full.streak(d), 2)
        self.assertEqual(rep["by_subject"], {"a": 3600, "b": 7200})

    def test_manual_and_overlap_do_not_inflate(self):
        d = dt.date(2026, 11, 24)
        manual = manual_record(None, dt.datetime.combine(d, dt.time(15)), 120)
        s = Stats([rec(d, 9, 0, 60), rec(d, 9, 30, 60), manual])
        self.assertEqual(s.total(d), 5400)
        self.assertEqual(s.day_report(d)["manual"], 7200)

    def test_empty_stats_do_not_crash(self):
        s = Stats([])
        d = dt.date(2026, 11, 24)
        self.assertEqual(s.day_report(d)["total"], 0)
        rep = s.range_report(d, d + dt.timedelta(days=6), today=d)
        self.assertEqual(rep["total"], 0)
        self.assertEqual(s.streak(d), 0)
        self.assertTrue(day_insights(s, d, d, 7200))


class StoreTests(unittest.TestCase):
    def test_roundtrip_and_habits(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = Store(tmp)
            sub = st.add_subject("Física", "#ff0000")
            st.add_session(rec(dt.date(2026, 11, 24), 9, 0, 30, sub["id"]))
            today = dt.date(2026, 11, 24)
            h = st.add_habit("Leer", today - dt.timedelta(days=3))
            st.set_habit(today - dt.timedelta(days=2), h["id"], True)
            st.settings["accent"] = "#123456"
            st.save_settings()
            st2 = Store(tmp)
            self.assertEqual(st2.settings["accent"], "#123456")
            self.assertEqual(len(st2.data["sessions"]), 1)
            rows = habits_for_range(st2.data, today - dt.timedelta(days=3), today, today)
            self.assertEqual(rows[0]["done"], 1)
            self.assertEqual(len(rows[0]["missed"]), 2)
            st2.update_subject(sub["id"], name="Física II")
            self.assertEqual(st2.data["sessions"][0]["subject_name"], "Física II")
            states = dict((x[0]["name"], x[1]) for x in habits_for_day(st2.data, today, today))
            self.assertEqual(states["Leer"], "pending")
            st2.remove_habit(h["id"], today)
            self.assertEqual(habits_for_day(st2.data, today, today), [])
            st.close()
            st2.close()

    def test_corrupt_file_recovers(self):
        with tempfile.TemporaryDirectory() as tmp:
            st = Store(tmp)
            st.add_session(rec(dt.date(2026, 11, 24), 9, 0, 30))
            st.add_session(rec(dt.date(2026, 11, 24), 10, 0, 30))
            st.backup()
            st.close()
            with open(st.db_path, "wb") as f:
                f.write(b"roto" * 1000)
            st2 = Store(tmp)
            self.assertEqual(len(st2.data["sessions"]), 2)
            self.assertTrue(st2.warnings)
            st2.export_csv(os.path.join(tmp, "x.csv"))
            st2.close()


if __name__ == "__main__":
    unittest.main()
