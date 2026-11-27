import datetime as dt
import os
import re
import sys
import threading
import time
import traceback

from PySide6.QtCore import QLockFile, QTimer, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication
from qfluentwidgets import FluentIcon, FluentWindow, NavigationItemPosition, Theme, setTheme, setThemeColor

from .activity import idle_seconds
from .stats import ALL, Stats
from .storage import Store
from .theme import ACCENTS, pal, valid_hex
from .timeengine import CLOCK_TOLERANCE, WORK, StudyEngine
from .util import fmt_dur, fmt_hms
from .views import VIEWS
from .widgets import choice

NAV = [("study", FluentIcon.PLAY, "Estudiar"), ("stats", FluentIcon.PIE_SINGLE, "Estadísticas"),
       ("subjects", FluentIcon.TAG, "Materias"), ("habits", FluentIcon.HEART, "Hábitos")]


class StudyApp(FluentWindow):
    def __init__(self, store):
        super().__init__()
        self.store = store
        self.engine = StudyEngine()
        self.last_result = None
        self.views = {}
        self.current_name = None
        self._stats_cache = (None, None)
        self._meta_cache = (None, None)
        self._day = dt.date.today()
        self._last_snapshot = 0.0
        self._last_stats_refresh = 0.0
        self._closing = False
        self._idle_warned = False
        self.setWindowTitle("StudyVlog")
        self.setMinimumSize(560, 520)
        self._restore_geometry()
        self.apply_theme(refresh=False)

        for name, icon, label in NAV:
            self._add_view(name, icon, label)
        self._add_view("settings", FluentIcon.SETTING, "Ajustes", NavigationItemPosition.BOTTOM)
        self.navigationInterface.setExpandWidth(220)
        self.stackedWidget.currentChanged.connect(self._on_page_changed)
        self.sync_nav()
        start = self.settings.get("start_page", "study")
        self.switchTo(self.views[start if start in ("study", "stats") else "study"])
        self._on_page_changed()

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(250)
        QTimer.singleShot(400, self._recover_interrupted)

    @property
    def settings(self):
        return self.store.settings

    def today(self):
        return dt.date.today()

    def _add_view(self, name, icon, label, position=NavigationItemPosition.TOP):
        view = VIEWS[name](self)
        self.views[name] = view
        self.addSubInterface(view, icon, label, position)

    def _report_exception(self, exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            with open(os.path.join(self.store.folder, "error.log"), "a", encoding="utf-8") as f:
                f.write(f"--- {dt.datetime.now().isoformat(timespec='seconds')} ---\n{text}\n")
        except OSError:
            pass
        print(text, file=sys.stderr)

    def _restore_geometry(self):
        screen = QApplication.primaryScreen().availableGeometry()
        sw, sh = screen.width(), screen.height()
        saved = self.settings.get("geometry")
        m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", saved) if isinstance(saved, str) else None
        if m:
            w, h, x, y = map(int, m.groups())
            w, h = min(w, sw), min(h, sh)
            x = max(screen.x(), min(x, screen.x() + sw - 120))
            y = max(screen.y(), min(y, screen.y() + sh - 120))
        else:
            w, h = min(1180, int(sw * 0.9)), min(780, int(sh * 0.88))
            x, y = screen.x() + (sw - w) // 2, screen.y() + max(0, (sh - h) // 3)
        self.setGeometry(x, y, w, h)

    def apply_theme(self, refresh=True):
        mode = self.settings.get("theme", "dark")
        setTheme({"dark": Theme.DARK, "light": Theme.LIGHT}.get(mode, Theme.AUTO))
        accent = self.settings.get("accent")
        setThemeColor(accent if valid_hex(accent) else ACCENTS[0][1])
        self._meta_cache = (None, None)
        if refresh:
            QTimer.singleShot(0, self.refresh_current)

    def refresh_current(self):
        v = self.views.get(self.current_name)
        if v:
            v.on_show()

    def refresh_all(self):
        self._meta_cache = (None, None)
        self.sync_nav()
        self.refresh_current()

    def sync_nav(self):
        on = bool(self.settings.get("habits_enabled"))
        item = self.navigationInterface.widget("habits")
        if item is not None:
            item.setVisible(on)
        if not on and self.current_name == "habits":
            self.switchTo(self.views["study"])

    def _on_page_changed(self, *_):
        w = self.stackedWidget.currentWidget()
        if w is None:
            return
        self.current_name = w.objectName()
        w.on_show()

    def get_stats(self, flt=ALL, live=True):
        sessions = self.store.data["sessions"]
        if live and self.engine.active:
            rec = self.engine.provisional_record()
            if rec:
                return Stats(sessions + [rec], flt)
        key = (self.store.rev, flt)
        if self._stats_cache[0] != key:
            self._stats_cache = (key, Stats(sessions, flt))
        return self._stats_cache[1]

    def subject_meta(self):
        if self._meta_cache[0] == self.store.rev and self._meta_cache[1] is not None:
            return self._meta_cache[1]
        meta = {None: ("Sin materia", pal().accent)}
        for s in self.store.data["sessions"]:
            sid = s.get("subject_id")
            if sid and s.get("subject_name"):
                meta[sid] = (s["subject_name"], s.get("subject_color") or pal().muted)
        for s in self.store.data["subjects"]:
            meta[s["id"]] = (s["name"], s["color"])
        self._meta_cache = (self.store.rev, meta)
        return meta

    def subject_color_map(self):
        return {k: v[1] for k, v in self.subject_meta().items()}

    def start_session(self, mode, subject, cfg):
        self.last_result = None
        self.engine.start(mode, subject, cfg, auto_next=self.settings["auto_next"])
        self._last_snapshot = 0.0
        self._idle_warned = False
        last_end = max((s.get("end", "") for s in self.store.data["sessions"] if s.get("mode") != "manual"),
                       default="")
        limit = self.engine.started_at + dt.timedelta(seconds=CLOCK_TOLERANCE)
        if last_end > limit.isoformat(timespec="seconds"):
            self.engine.flags.add("clock")
        self._snapshot()

    def finish_session(self, completed=False):
        rec = self.engine.take_result() if completed else self.engine.finish()
        self._store_record(rec)

    def discard_session(self):
        self.engine.discard()
        self.store.set_active(None)
        self.last_result = None
        self._refresh_study()

    def _store_record(self, rec):
        minimum = int(self.settings.get("min_save_seconds", 60))
        if rec and rec["segments"] and rec["seconds"] >= minimum:
            self.store.add_session(rec)
            self.last_result = rec
        else:
            self.last_result = {"too_short": True, "seconds": rec["seconds"] if rec else 0, "min": minimum}
        self.store.set_active(None)
        self._refresh_study()
        if self.current_name == "stats":
            self.views["stats"].refresh(keep_scroll=True)

    def _refresh_study(self):
        v = self.views.get("study")
        if v:
            v.render()

    def _snapshot(self):
        self.store.set_active(self.engine.provisional_record())

    def _recover_interrupted(self):
        rec = self.store.data.get("active")
        if not rec:
            return
        if not isinstance(rec, dict) or rec.get("seconds", 0) < int(self.settings.get("min_save_seconds", 60)):
            self.store.set_active(None)
            return
        rec = dict(rec)
        rec.pop("live", None)
        when = dt.datetime.fromisoformat(rec["start"]).strftime("%d/%m a las %H:%M")
        res = choice(self, "Sesión interrumpida",
                     f"La app se cerró durante una sesión iniciada el {when}. Se alcanzaron a registrar "
                     f"{fmt_dur(rec['seconds'])} de estudio. ¿Quieres guardarla?",
                     [("Descartar", "discard", "ghost"), ("Guardar", "save", "primary")])
        if res == "save":
            self.store.add_session(rec)
            self.last_result = rec
        self.store.set_active(None)
        self.refresh_current()

    def _tick(self):
        try:
            self._tick_inner()
        except Exception:
            self._report_exception(*sys.exc_info())

    def _tick_inner(self):
        eng = self.engine
        now = time.monotonic()
        self.handle_events(eng.tick() if eng.active else [])
        self._check_idle()
        study = self.views.get("study")
        if study and self.current_name == "study":
            study.refresh_live()
        if eng.active:
            if now - self._last_snapshot > 10:
                self._last_snapshot = now
                self._snapshot()
            label = fmt_hms(eng.remaining() if eng.remaining() is not None else eng.study_secs())
            suffix = " (pausa)" if eng.paused else " · ¿Sigues ahí?" if self._idle_warned else ""
            self.setWindowTitle(f"{label} · StudyVlog{suffix}")
        else:
            self.setWindowTitle("StudyVlog")
        today = dt.date.today()
        if today != self._day:
            self._day = today
            self.refresh_current()
        elif self.current_name == "stats" and eng.active and now - self._last_stats_refresh > 30:
            self._last_stats_refresh = now
            self.views["stats"].refresh(keep_scroll=True)

    def _check_idle(self):
        eng = self.engine
        idle = idle_seconds()
        if idle is None or not eng.active or eng.paused or eng.status != WORK:
            self._idle_warned = False
            return
        limit = max(3, min(60, int(self.settings.get("idle_limit_min", 10)))) * 60
        if idle >= limit:
            eng.idle_pause(idle)
            self._idle_warned = False
            self._snapshot()
            self.alert(3)
            self._refresh_study()
        elif idle >= limit - 60:
            if not self._idle_warned:
                self._idle_warned = True
                self.alert(1)
        else:
            self._idle_warned = False

    def handle_events(self, events):
        for ev in events:
            if ev == "finished":
                self.finish_session(completed=True)
                self.alert(3)
            elif ev == "suspended":
                self._snapshot()
                self.alert(2)
                self._refresh_study()
            elif ev == "phase_change":
                self.alert(2)
                self._refresh_study()

    def alert(self, beeps):
        if self.settings.get("sound"):
            threading.Thread(target=self._beep, args=(beeps,), daemon=True).start()
        if self.settings.get("notify"):
            if self.isMinimized():
                self.showNormal()
            self.raise_()
            self.activateWindow()

    def _beep(self, n):
        try:
            import winsound
            for _ in range(n):
                winsound.Beep(1047, 140)
                winsound.Beep(1319, 200)
                time.sleep(0.12)
        except Exception:
            QApplication.beep()

    def closeEvent(self, e):
        if self.engine.active:
            res = choice(self, "Sesión en curso",
                         f"Llevas {fmt_dur(self.engine.study_secs())} de estudio en esta sesión. "
                         "¿Qué quieres hacer antes de salir?",
                         [("Seguir estudiando", "cancel", "ghost"), ("Descartar y salir", "discard", "danger"),
                          ("Guardar y salir", "save", "primary")])
            if res in (None, "cancel"):
                e.ignore()
                return
            if res == "save":
                rec = self.engine.finish()
                if rec and rec["segments"] and rec["seconds"] >= int(self.settings.get("min_save_seconds", 60)):
                    self.store.add_session(rec)
            self.store.set_active(None)
        try:
            if not (self.isMaximized() or self.isMinimized()):
                g = self.geometry()
                self.settings["geometry"] = f"{g.width()}x{g.height()}+{g.x()}+{g.y()}"
            self.store.save_settings()
        except Exception:
            pass
        e.accept()


def main(data_dir=None):
    store = Store(data_dir)
    try:
        scale = float(store.settings.get("font_scale", 1.0))
    except (TypeError, ValueError):
        scale = 1.0
    if abs(scale - 1.0) > 0.01:
        os.environ["QT_SCALE_FACTOR"] = str(max(0.8, min(1.5, scale)))
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    qapp = QApplication(sys.argv)
    qapp.setFont(QFont("Segoe UI", 10))
    lock = QLockFile(os.path.join(store.folder, "app.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(100):
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.information(None, "StudyVlog", "StudyVlog ya está abierto.")
        sys.exit(0)
    win = StudyApp(store)
    sys.excepthook = win._report_exception
    win.show()
    sys.exit(qapp.exec())
