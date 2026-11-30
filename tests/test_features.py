import datetime as dt
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from studyvlog.analysis import analyze, break_samples, compare, session_metrics
from studyvlog.categories import DISTRACTION, GAME, NEUTRAL, STUDY, Classifier
from studyvlog.stats import Stats
from studyvlog.storage import DISCARDED, SHORT, Store, adopt_legacy, read_dataset
from studyvlog.tracker import UsageRecorder, is_game, site_from_title
from tests.test_core import make, rec, run

DAY = dt.date(2026, 11, 24)


class TempStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def store(self, folder=None):
        st = Store(folder or self.tmp.name)
        self.addCleanup(st.close)
        return st


class StoreTests(TempStore):
    def test_migration_keeps_original_and_quarantines_invalid(self):
        old = {"version": 1, "subjects": [{"id": "m1", "name": "Mate", "color": "#fff"}],
               "sessions": [rec(DAY, 9, 0, 30), {"id": "roto", "segments": [["no es fecha", 1]]}],
               "habits": [], "habit_log": {}, "active": None}
        path = os.path.join(self.tmp.name, "data.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(old, f)
        st = self.store()
        self.assertEqual((len(st.data["sessions"]), len(st.data["subjects"])), (1, 1))
        self.assertTrue(st.warnings)
        self.assertEqual(st.db.execute("SELECT COUNT(*) FROM quarantine").fetchone()[0], 1)
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), old)
        st.close()
        self.assertEqual(len(self.store().data["sessions"]), 1)

    def test_adopt_legacy_copies_once(self):
        source, target = os.path.join(self.tmp.name, "old"), os.path.join(self.tmp.name, "new")
        os.makedirs(source)
        os.makedirs(target)
        with open(os.path.join(source, "data.json"), "w") as f:
            f.write("{}")
        self.assertEqual(adopt_legacy(target, [source]), source)
        self.assertIsNone(adopt_legacy(target, [source]))
        self.assertTrue(os.path.exists(os.path.join(source, "data.json")))

    def test_hidden_sessions_are_stored_but_not_shown(self):
        st = self.store()
        st.add_session(rec(DAY, 9, 0, 30))
        st.add_session(rec(DAY, 10, 0, 1), SHORT)
        st.add_session(rec(DAY, 11, 0, 5), DISCARDED)
        self.assertEqual(len(st.data["sessions"]), 1)
        self.assertEqual(len(read_dataset(st.db_path)["sessions"]), 3)
        backup = os.path.join(self.tmp.name, "b.json")
        st.export_json(backup)
        st.reset_all()
        self.assertEqual(read_dataset(st.db_path)["sessions"], [])
        st.import_json(backup)
        self.assertEqual(len(st.data["sessions"]), 1)
        self.assertEqual(len(read_dataset(st.db_path)["sessions"]), 3)

    def test_usage_trim_summary_and_tasks(self):
        st = self.store()
        session = st.add_session(rec(DAY, 9, 0, 30, "m1"))
        row = {"session_id": session["id"], "app": "chrome.exe", "name": "Chrome", "site": "YouTube",
               "phase": "work", "kind": None, "track": None}
        st.add_usage(dict(row, start="2026-11-24T09:00:00", secs=600))
        st.add_usage(dict(row, start="2026-11-24T09:10:00", secs=600))
        st.trim_usage(session["id"], dt.datetime(2026, 11, 24, 9, 5))
        summary = st.usage_summary(DAY, DAY, "m1")
        self.assertEqual([x["secs"] for x in summary], [300])
        task = st.add_task("m1", "Ejercicios")
        st.set_task_done(task["id"], True, "s1")
        self.assertEqual(st.tasks("m1"), [])
        self.assertEqual(len(st.tasks("m1", "s1")), 1)
        st.delete_session(session["id"])
        self.assertEqual(st.usage_summary(), [])


class FakeProbe:
    def __init__(self):
        self.info = {"app": "winword.exe", "name": "Word", "site": None, "kind": None, "track": None}

    def sample(self):
        return dict(self.info) if self.info else None


class TrackerTests(TempStore):
    def test_site_never_keeps_page_title(self):
        self.assertEqual(site_from_title("Receta secreta - YouTube - Google Chrome"), "YouTube")
        self.assertEqual(site_from_title("(3) Recibidos - yo@mail.com - Gmail - Google Chrome"), "Gmail")
        self.assertEqual(site_from_title("Mi diario privado - Google Chrome"), "Otra página")
        self.assertEqual(site_from_title("Hola - persona@mail.com - Google Chrome"), "Otra página")
        self.assertIsNone(site_from_title("Algo - [InPrivate] - Microsoft Edge"))

    def test_games_and_categories(self):
        self.assertTrue(is_game(r"D:\Steam\steamapps\common\Juego\juego.exe"))
        self.assertFalse(is_game(r"C:\Program Files\Epic Games\Launcher\x.exe"))
        c = Classifier({("site:youtube", "m1"): STUDY, ("app:winword.exe", ""): DISTRACTION})
        self.assertEqual(c.category("chrome.exe", "YouTube", None, "m1"), STUDY)
        self.assertEqual(c.category("chrome.exe", "YouTube", None, "m2"), NEUTRAL)
        self.assertEqual(c.category("winword.exe"), DISTRACTION)
        self.assertEqual(c.category("x.exe", None, "game"), GAME)

    def test_recorder_writes_one_row_per_change(self):
        st, probe = self.store(), FakeProbe()
        recorder = UsageRecorder(st, probe)
        for t in (0, 2, 4):
            recorder.sample("s", "work", t)
        probe.info["app"] = "chrome.exe"
        recorder.sample("s", "work", 6)
        recorder.close(8)
        rows = read_dataset(st.db_path)["usage"]["s"]
        self.assertEqual([(r["app"], r["secs"]) for r in rows], [("winword.exe", 6), ("chrome.exe", 2)])


class EventAndAnalysisTests(unittest.TestCase):
    def pomodoro(self, auto_next=True):
        ft, e = make()
        e.start("pomodoro", {"id": "m1"}, {"work": 10, "break": 5, "cycles": 2}, auto_next=auto_next, goal="x")
        return ft, e

    def test_phase_log(self):
        ft, e = self.pomodoro()
        run(ft, e, 600 + 300 + 600)
        r = e.take_result()
        self.assertEqual([(p["kind"], p["secs"]) for p in r["phases"]],
                         [("work", 600), ("break", 300), ("work", 600)])
        self.assertEqual(r["goal"], "x")

    def test_break_return_and_first_pause(self):
        ft, e = self.pomodoro(auto_next=False)
        run(ft, e, 600)
        e.resume()
        run(ft, e, 300)
        ft.advance(90)
        e.resume()
        run(ft, e, 300)
        e.pause()
        ft.advance(60)
        e.resume()
        run(ft, e, 300)
        r = e.take_result()
        sample = break_samples(r, [], Classifier())[5]
        self.assertEqual((sample["return"], sample["pauses"], sample["abandon"]), (90, 1, 0))
        self.assertAlmostEqual(sample["share"], 0.5)

    def test_abandoned_during_break(self):
        ft, e = self.pomodoro()
        run(ft, e, 700)
        sample = break_samples(e.finish(), [], Classifier())[5]
        self.assertEqual(sample["abandon"], 1)

    def test_distraction_lowers_score(self):
        r = rec(DAY, 9, 0, 30)
        row = {"phase": "work", "secs": 900, "start": r["start"], "app": "tiktok.exe", "name": "TikTok"}
        clean = session_metrics(r, [dict(row, app="winword.exe")], Classifier())
        distracted = session_metrics(r, [row], Classifier())
        self.assertLess(distracted["score"], clean["score"])

    def test_concentration_ignores_time_between_sessions(self):
        report = Stats([rec(DAY, 8, 0, 30), rec(DAY, 20, 0, 30)]).day_report(DAY)
        self.assertAlmostEqual(report["efficiency"], 1.0)

    def test_compare_needs_a_real_difference(self):
        self.assertTrue(compare([80] * 6, [50] * 6)["clear"])
        self.assertFalse(compare([81] * 6, [80] * 6)["clear"])

    def test_goals_are_reflected_in_findings(self):
        session = dict(rec(DAY, 9, 0, 30), rating={"goal": "partial"})
        data = {"sessions": [session], "usage": {}, "rules": {}, "habits": [], "habit_log": {}, "tasks_done": 2}
        text = next(f["text"] for f in analyze(data)["findings"] if f["key"] == "goals")
        self.assertIn("50%", text)
        self.assertIn("2", text)

    def test_empty_and_small_datasets(self):
        empty = {"sessions": [], "usage": {}, "rules": {}, "habits": [], "habit_log": {}}
        result = analyze(empty)
        self.assertTrue(any(not f["ready"] for f in result["findings"]))
        one = dict(empty, sessions=[rec(DAY, 9, 0, 30)])
        self.assertTrue(analyze(one, one["sessions"][0]["id"])["tip"])


if __name__ == "__main__":
    unittest.main()
