import ctypes
import datetime as dt
import os
import re
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import traceback

from . import __version__
from .stats import ALL, Stats, habits_for_day
from .storage import Store
from .theme import Theme, blend, px, set_scale
from .timeengine import StudyEngine
from .util import fmt_dur, fmt_hms
from .widgets import Lbl, apply_ttk, choice, install_wheel, round_rect

NAV = [("study", "▶", "Estudiar"), ("stats", "◔", "Estadísticas"), ("subjects", "❖", "Materias"),
       ("habits", "✔", "Hábitos"), ("settings", "⚙", "Ajustes")]
COMPACT_WIDTH = 860


def system_is_dark():
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except Exception:
        return True


class App:
    def __init__(self, data_dir=None):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        self.root = tk.Tk()
        self.root.withdraw()
        set_scale(self.root.winfo_fpixels("1i") / 96.0)
        self.store = Store(data_dir)
        self.engine = StudyEngine()
        self.last_result = None
        self.views, self.current = {}, None
        self.compact = False
        self._stats_cache = (None, None)
        self._meta_cache = (None, None)
        self._day = dt.date.today()
        self._last_snapshot = 0.0
        self._last_stats_refresh = 0.0
        self._resize_job = None
        fams = set(tkfont.families())
        self.family = "Segoe UI" if "Segoe UI" in fams else ("Helvetica" if "Helvetica" in fams else "TkDefaultFont")
        self.root.title("StudyVlog")
        self.root.report_callback_exception = self._report_exception
        self._restore_geometry()
        self.root.minsize(px(500), px(460))
        install_wheel(self.root)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind("<Configure>", self._on_resize)
        self.current_name = self.store.settings.get("start_page", "study")
        if self.current_name not in dict((n, 1) for n, _, _ in NAV):
            self.current_name = "study"
        self.build()
        self.root.deiconify()
        self.root.after(250, self._tick)
        self.root.after(400, self._recover_interrupted)

    @property
    def settings(self):
        return self.store.settings

    def today(self):
        return dt.date.today()

    def _report_exception(self, exc, val, tb):
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            with open(os.path.join(self.store.folder, "error.log"), "a", encoding="utf-8") as f:
                f.write(f"--- {dt.datetime.now().isoformat(timespec='seconds')} ---\n{text}\n")
        except OSError:
            pass
        print(text)

    def _restore_geometry(self):
        geo = self.settings_geometry()
        self.root.geometry(geo)

    def settings_geometry(self):
        saved = self.store.settings.get("geometry")
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        if isinstance(saved, str):
            m = re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", saved)
            if m:
                w, h, x, y = map(int, m.groups())
                w, h = min(w, sw), min(h, sh)
                x = max(0, min(x, sw - 120))
                y = max(0, min(y, sh - 120))
                return f"{w}x{h}+{x}+{y}"
        w, h = min(px(1120), int(sw * 0.9)), min(px(760), int(sh * 0.88))
        return f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 3)}"

    def resolve_theme(self):
        s = self.settings
        mode = s["theme"]
        if mode == "system":
            mode = "dark" if system_is_dark() else "light"
        if mode not in ("dark", "light"):
            mode = "dark"
        try:
            scale = float(s["font_scale"])
        except (TypeError, ValueError):
            scale = 1.0
        self.theme = Theme(mode, s["accent"], max(0.8, min(1.5, scale)), self.family)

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
        meta = {None: ("Sin materia", self.theme.accent)}
        for s in self.store.data["sessions"]:
            sid = s.get("subject_id")
            if sid and s.get("subject_name"):
                meta[sid] = (s["subject_name"], s.get("subject_color") or self.theme.muted)
        for s in self.store.data["subjects"]:
            meta[s["id"]] = (s["name"], s["color"])
        self._meta_cache = (self.store.rev, meta)
        return meta

    def subject_color_map(self):
        return {k: v[1] for k, v in self.subject_meta().items()}

    def build(self):
        self.resolve_theme()
        t = self.theme
        apply_ttk(self.root, t)
        self._meta_cache = (None, None)
        for w in self.root.winfo_children():
            w.destroy()
        self.views = {}
        self.root.configure(bg=t.bg)
        self.root.update_idletasks()
        self.compact = self._width() < px(COMPACT_WIDTH)
        self.sidebar = tk.Frame(self.root, bg=t.side)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.content = tk.Frame(self.root, bg=t.bg)
        self.content.pack(side="left", fill="both", expand=True)
        self._build_sidebar()
        names = [n for n, _, _ in NAV if n != "habits" or self.settings["habits_enabled"]]
        if self.current_name not in names:
            self.current_name = "study"
        self.show(self.current_name)

    def _nav_items(self):
        return [x for x in NAV if x[0] != "habits" or self.settings["habits_enabled"]]

    def _build_sidebar(self):
        t = self.theme
        for w in self.sidebar.winfo_children():
            w.destroy()
        self.sidebar.configure(width=px(74) if self.compact else px(224))
        head = tk.Frame(self.sidebar, bg=t.side)
        head.pack(fill="x", padx=px(18), pady=(px(24), px(20)))
        tk.Label(head, text="◉", font=t.font(16, "bold"), fg=t.accent, bg=t.side).pack(side="left")
        if not self.compact:
            Lbl(head, t, " StudyVlog", 15, "bold").pack(side="left")
        self.nav_btns = {}
        for name, icon, label in self._nav_items():
            c = tk.Canvas(self.sidebar, height=px(46), bg=t.side, highlightthickness=0, bd=0, cursor="hand2")
            c.pack(fill="x", padx=px(12), pady=px(2))
            c.bind("<Button-1>", lambda e, n=name: self.show(n))
            c.bind("<Configure>", lambda e: self._paint_nav())
            self.nav_btns[name] = (c, icon, label)
        self.side_info = tk.Label(self.sidebar, text="", font=t.font(9), fg=t.muted, bg=t.side,
                                  justify="left", anchor="w", wraplength=px(180))
        if not self.compact:
            self.side_info.pack(side="bottom", fill="x", padx=px(22), pady=px(18))
        self._paint_nav()
        self.update_side_info()

    def _paint_nav(self):
        t = self.theme
        for name, (c, icon, label) in self.nav_btns.items():
            w, h = c.winfo_width(), c.winfo_height()
            if w < 10:
                continue
            on = name == self.current_name
            c.delete("all")
            if on:
                round_rect(c, 0, 0, w - 1, h - 1, px(12), fill=t.accent_soft, outline="")
            fg = t.accent if on else t.muted
            if self.compact:
                c.create_text(w / 2, h / 2, text=icon, font=t.font(13), fill=fg)
            else:
                c.create_text(px(18), h / 2, text=icon, font=t.font(13), fill=fg)
                c.create_text(px(46), h / 2, text=label, font=t.font(11, "bold"), fill=t.text if on else t.muted,
                              anchor="w")

    def update_side_info(self):
        if self.compact or not self.side_info.winfo_exists():
            return
        today = self.today()
        st = self.get_stats(ALL, live=False)
        total = st.total(today) + (self.engine.study_secs() if self.engine.active else 0)
        streak = st.streak(today)
        self.side_info.configure(text=f"Hoy: {fmt_dur(total)}\nRacha: {streak} {'día' if streak == 1 else 'días'}")

    def show(self, name):
        from .views import VIEWS
        if self.current and self.current in self.views:
            self.views[self.current].pack_forget()
        self.current_name = self.current = name
        if name not in self.views:
            self.views[name] = VIEWS[name](self.content, self)
        self.views[name].pack(fill="both", expand=True)
        self.views[name].on_show()
        self._paint_nav()
        self.update_side_info()

    def rebuild(self, view=None):
        if view:
            self.current_name = view
        self.current = None
        self.build()

    def _width(self):
        m = re.match(r"(\d+)x", self.root.geometry())
        return int(m.group(1)) if m else self.root.winfo_width()

    def _on_resize(self, e):
        if e.widget is not self.root:
            return
        if self._resize_job:
            self.root.after_cancel(self._resize_job)
        self._resize_job = self.root.after(120, self._apply_resize)

    def _apply_resize(self):
        self._resize_job = None
        compact = self._width() < px(COMPACT_WIDTH)
        if compact != self.compact:
            self.compact = compact
            self._build_sidebar()
            for v in self.views.values():
                v.on_resize()

    def start_session(self, mode, subject, cfg):
        self.last_result = None
        self.engine.start(mode, subject, cfg, auto_next=self.settings["auto_next"])
        self._last_snapshot = 0.0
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
        if rec and rec["seconds"] >= minimum:
            self.store.add_session(rec)
            self.last_result = rec
        else:
            self.last_result = {"too_short": True, "seconds": rec["seconds"] if rec else 0, "min": minimum}
        self.store.set_active(None)
        self._refresh_study()
        self.update_side_info()

    def _refresh_study(self):
        v = self.views.get("study")
        if v:
            v.render()

    def _snapshot(self):
        rec = self.engine.provisional_record()
        self.store.set_active(rec)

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
        self.show(self.current_name)

    def _tick(self):
        try:
            self._tick_inner()
        except Exception:
            self._report_exception(*__import__("sys").exc_info())
        self.root.after(250, self._tick)

    def _tick_inner(self):
        eng = self.engine
        now = time.monotonic()
        self.handle_events(eng.tick() if eng.active else [])
        study = self.views.get("study")
        if study and self.current == "study":
            study.refresh_live()
        if eng.active:
            if now - self._last_snapshot > 10:
                self._last_snapshot = now
                self._snapshot()
            label = fmt_hms(eng.remaining() if eng.remaining() is not None else eng.study_secs())
            self.root.title(f"{label} · StudyVlog" + (" (pausa)" if eng.paused else ""))
        else:
            self.root.title("StudyVlog")
        today = dt.date.today()
        if today != self._day:
            self._day = today
            self.show(self.current_name)
        elif self.current == "stats" and eng.active and now - self._last_stats_refresh > 30:
            self._last_stats_refresh = now
            v = self.views.get("stats")
            if v:
                v.refresh(keep_scroll=True)
        if int(now) % 5 == 0:
            self.update_side_info()

    def handle_events(self, events):
        for ev in events:
            if ev == "finished":
                self.finish_session(completed=True)
                self.alert(3)
            elif ev == "phase_change":
                self.alert(2)
                self._refresh_study()

    def alert(self, beeps):
        if self.settings.get("sound"):
            threading.Thread(target=self._beep, args=(beeps,), daemon=True).start()
        if self.settings.get("notify"):
            try:
                if self.root.state() == "iconic":
                    self.root.deiconify()
                self.root.lift()
                self.root.attributes("-topmost", True)
                self.root.after(1500, lambda: self.root.attributes("-topmost", False))
            except tk.TclError:
                pass

    def _beep(self, n):
        try:
            import winsound
            for i in range(n):
                winsound.Beep(1047, 140)
                winsound.Beep(1319, 200)
                time.sleep(0.12)
        except Exception:
            try:
                self.root.bell()
            except tk.TclError:
                pass

    def on_close(self):
        if self.engine.active:
            res = choice(self, "Sesión en curso",
                         f"Llevas {fmt_dur(self.engine.study_secs())} de estudio en esta sesión. "
                         "¿Qué quieres hacer antes de salir?",
                         [("Seguir estudiando", "cancel", "ghost"), ("Descartar y salir", "discard", "danger"),
                          ("Guardar y salir", "save", "primary")])
            if res in (None, "cancel"):
                return
            if res == "save":
                rec = self.engine.finish()
                if rec and rec["seconds"] >= int(self.settings.get("min_save_seconds", 60)):
                    self.store.add_session(rec)
            self.store.set_active(None)
        try:
            self.settings["geometry"] = self.root.geometry() if self.root.state() == "normal" else \
                self.settings.get("geometry")
            self.store.save_settings()
        except Exception:
            pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


def main():
    App().run()
