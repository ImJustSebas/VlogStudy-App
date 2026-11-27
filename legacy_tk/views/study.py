import datetime as dt
import time
import tkinter as tk

from ..charts import Ring
from ..stats import ALL
from ..theme import SUBJECT_COLORS, blend, px
from ..util import date_long, fmt_clock, fmt_dur, fmt_hms
from ..widgets import (Btn, Card, FlowGrid, Lbl, Pill, ProgressBar, Segmented, Select, Spin, WrapLabel, WrapRow,
                       ask_text, confirm, info)
from .base import BaseView

MODES = [("pomodoro", "Pomodoro"), ("timer", "Temporizador"), ("stopwatch", "Cronómetro")]
MODE_NAMES = {"pomodoro": "Pomodoro", "timer": "Temporizador", "stopwatch": "Cronómetro", "manual": "Manual"}
MODE_HELP = {
    "pomodoro": "Ciclos de trabajo y descanso. Al terminar el último ciclo la sesión se guarda sola.",
    "timer": "Estudio continuo durante el tiempo que elijas. Al llegar a cero la sesión se guarda sola.",
    "stopwatch": "Sin límite: tú decides cuándo parar. Al detenerlo se guarda lo que duró.",
}


class StudyView(BaseView):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.state = None
        self._last_sec = -1
        self.page = self.make_page()
        self.heading(self.page, "Estudiar", date_long(app.today()))
        self.main = tk.Frame(self.page, bg=self.t.bg)
        self.main.pack(fill="x")
        self._build_today_card()
        self.subject_id = None
        self.mode = app.settings.get("last_mode", "pomodoro")
        if self.mode not in MODE_NAMES:
            self.mode = "pomodoro"
        self.render()

    def on_show(self):
        self.render()

    def render(self):
        eng = self.app.engine
        for w in self.main.winfo_children():
            w.destroy()
        self.ring = None
        if eng.active:
            self.state = "running"
            self._render_running()
        elif self.app.last_result:
            self.state = "result"
            self._render_result()
        else:
            self.state = "setup"
            self._render_setup()
        self._last_sec = -1
        self._update_today()

    def refresh_live(self):
        sec = int(time.time())
        if sec == self._last_sec:
            return
        self._last_sec = sec
        if self.state == "running" and self.app.engine.active:
            self._update_running()
        self._update_today()

    def _subject_options(self):
        opts = [(None, "Sin materia")]
        opts += [(s["id"], s["name"]) for s in self.app.store.data["subjects"]]
        return opts

    def _render_setup(self):
        t, app = self.t, self.app
        card = Card(self.main, t, pad=26)
        card.pack(fill="x", pady=(0, px(18)))
        c = card.inner
        Lbl(c, t, "Nueva sesión", 15, "bold", anchor="w").pack(fill="x")

        last = app.settings.get("last_subject")
        ids = [s["id"] for s in app.store.data["subjects"]]
        if self.subject_id not in ids:
            self.subject_id = last if last in ids else (ids[0] if ids else None)

        Lbl(c, t, "Materia", 9, color=t.muted, anchor="w").pack(fill="x", pady=(px(18), px(6)))
        row = tk.Frame(c, bg=t.surface)
        row.pack(fill="x")
        self.subject_sel = Select(row, t, self._subject_options(), self.subject_id, self._on_subject, width=22)
        self.subject_sel.pack(side="left")
        Btn(row, t, "+ Nueva materia", self._quick_subject, "soft", pady=7, weight="bold").pack(side="left", padx=px(8))
        if not ids:
            WrapLabel(c, t, "Crea materias para saber cuánto tiempo dedicas a cada una en tus estadísticas.",
                      9, color=t.muted).pack(fill="x", pady=(px(6), 0))

        Lbl(c, t, "Modo", 9, color=t.muted, anchor="w").pack(fill="x", pady=(px(20), px(6)))
        seg = Segmented(c, t, MODES, self.mode, self._on_mode)
        seg.pack(anchor="w")
        self.help_l = WrapLabel(c, t, MODE_HELP[self.mode], 9, color=t.muted)
        self.help_l.pack(fill="x", pady=(px(10), px(14)))
        self.params = tk.Frame(c, bg=t.surface)
        self.params.pack(fill="x")
        self._build_params()
        self.start_btn = Btn(c, t, "▶  Empezar a estudiar", self._start, "primary", size=13, pady=15, radius=16,
                             shadow=True)
        self.start_btn.pack(fill="x", pady=(px(24), 0))
        self._validate()

    def _on_subject(self, v):
        self.subject_id = v

    def _on_mode(self, m):
        self.mode = m
        self.help_l.configure(text=MODE_HELP[m])
        self._build_params()
        self._validate()

    def _quick_subject(self):
        name = ask_text(self.app, "Nueva materia", "Nombre de la materia")
        if not name:
            return
        n = len(self.app.store.data["subjects"])
        s = self.app.store.add_subject(name, SUBJECT_COLORS[n % len(SUBJECT_COLORS)])
        self.subject_id = s["id"]
        self.render()

    def _spin_group(self, parent, label, value, lo, hi, step=1):
        t = self.t
        f = tk.Frame(parent, bg=t.surface)
        Lbl(f, t, label, 9, color=t.muted, anchor="w").pack(fill="x", pady=(0, px(4)))
        sp = Spin(f, t, value, lo, hi, step, command=lambda v: self._summary())
        sp.pack(anchor="w")
        return f, sp

    def _build_params(self):
        t, s = self.t, self.app.settings
        for w in self.params.winfo_children():
            w.destroy()
        self.spins = {}
        if self.mode == "stopwatch":
            self.summary_l = None
            return
        grid = FlowGrid(self.params, min_col=140, gap=14, bg=t.surface)
        grid.pack(fill="x")
        if self.mode == "pomodoro":
            p = s["pomodoro"]
            specs = [("work", "Trabajo (min)", p["work"], 1, 240, 5), ("break", "Descanso (min)", p["break"], 0, 120, 1),
                     ("cycles", "Repeticiones", p["cycles"], 1, 24, 1)]
        else:
            p = s["timer"]
            specs = [("hours", "Horas", p["hours"], 0, 23, 1), ("minutes", "Minutos", p["minutes"], 0, 59, 5)]
        for key, label, val, lo, hi, step in specs:
            f, sp = self._spin_group(grid, label, val, lo, hi, step)
            self.spins[key] = sp
            grid.add(f)
        self.badges = WrapRow(self.params, gap=8, bg=t.surface)
        self.badges.pack(fill="x", pady=(px(14), 0))
        self.pill_a = self.badges.add(Pill(self.badges, t, "", "soft", 10))
        self.pill_b = self.badges.add(Pill(self.badges, t, "", "muted", 10)) if self.mode == "pomodoro" else None
        self.summary_l = self.pill_a
        self._summary()

    def _cfg(self):
        return {k: sp.get() for k, sp in self.spins.items()}

    def _summary(self):
        if not getattr(self, "summary_l", None):
            return
        cfg = self._cfg()
        if self.mode == "pomodoro":
            w, b, n = cfg["work"], cfg["break"], cfg["cycles"]
            total_study = w * n * 60
            total = total_study + b * (n - 1) * 60
            self.pill_a.configure(text=f"Estudio total  {fmt_dur(total_study)}")
            self.pill_b.configure(text=f"Con descansos  {fmt_dur(total)}")
        else:
            mins = cfg["hours"] * 60 + cfg["minutes"]
            self.pill_a.configure(text=f"Duración  {fmt_dur(mins * 60)}" if mins else "Elige al menos 1 minuto")
        self._validate()

    def _validate(self):
        if not hasattr(self, "start_btn") or not self.start_btn.winfo_exists():
            return
        ok = True
        if self.mode == "timer":
            cfg = self._cfg()
            ok = cfg["hours"] * 60 + cfg["minutes"] > 0
        self.start_btn.set_disabled(not ok)

    def _start(self):
        app = self.app
        for sp in self.spins.values():
            sp.commit()
        cfg = self._cfg()
        subject = app.store.subject(self.subject_id)
        s = app.settings
        s["last_mode"], s["last_subject"] = self.mode, self.subject_id
        if self.mode == "pomodoro":
            s["pomodoro"] = {"work": cfg["work"], "break": cfg["break"], "cycles": cfg["cycles"]}
        elif self.mode == "timer":
            s["timer"] = {"hours": cfg["hours"], "minutes": cfg["minutes"]}
        app.store.save_settings()
        try:
            app.start_session(self.mode, subject, cfg)
        except ValueError as e:
            info(app, "No se pudo empezar", str(e))
            return
        self.render()

    def _render_running(self):
        t, app = self.t, self.app
        eng = app.engine
        card = Card(self.main, t, pad=26)
        card.pack(fill="x", pady=(0, px(18)))
        c = card.inner
        name = (eng.subject or {}).get("name") or "Sin materia"
        color = (eng.subject or {}).get("color") or t.muted
        head = tk.Frame(c, bg=t.surface)
        head.pack(fill="x")
        tk.Label(head, text="●", fg=color, bg=t.surface, font=t.font(12)).pack(side="left")
        Lbl(head, t, f" {name}", 12, "bold").pack(side="left")
        self.mode_l = Lbl(head, t, "", 10, color=t.muted)
        self.mode_l.pack(side="right")
        self.ring = Ring(c, t, height=300)
        self.ring.pack(fill="x", pady=(px(8), px(8)))
        self.info_l = Lbl(c, t, "", 10, color=t.muted)
        self.info_l.pack(fill="x", pady=(0, px(12)))
        grid = FlowGrid(c, min_col=150, gap=10, bg=t.surface)
        grid.pack(fill="x")
        self.pause_btn = Btn(grid, t, "⏸  Pausar", self._toggle_pause, "soft", pady=10)
        grid.add(self.pause_btn)
        if eng.mode == "pomodoro" and len(eng.phases) > 1:
            self.skip_btn = Btn(grid, t, "⏭  Saltar fase", self._skip, "ghost", pady=10)
            grid.add(self.skip_btn)
        grid.add(Btn(grid, t, "■  Terminar y guardar", self._finish, "primary", pady=10))
        grid.add(Btn(grid, t, "✕  Descartar", self._discard, "danger", pady=10))
        self._update_running()

    def _update_running(self):
        t, eng = self.t, self.app.engine
        if not self.ring or not self.ring.winfo_exists():
            return
        kind = eng.phases[eng.idx][0]
        rem = eng.remaining()
        if eng.mode == "stopwatch":
            secs = eng.study_secs()
            main, prog = fmt_hms(secs), (secs % 60) / 60.0
            sub = "En pausa" if eng.paused else "Estudiando"
            color = t.accent
        else:
            main = fmt_hms(rem if rem is not None else 0)
            prog = eng.progress()
            if kind == "break":
                sub, color = "Descanso", t.success
            else:
                sub, color = "Trabajo", t.accent
            if eng.mode == "pomodoro":
                sub += f"  ·  ciclo {eng.cycle_index}/{eng.cycles_total}" if kind == "work" else ""
            if eng.paused:
                sub = f"{sub}  ·  en pausa"
        self.ring.update_state(prog, main, sub, color if not eng.paused else t.muted)
        self.mode_l.configure(text=MODE_NAMES[eng.mode])
        start = fmt_clock(eng.started_at, self.app.settings["time_format"])
        self.info_l.configure(text=f"Inicio {start}  ·  Estudiado en esta sesión: {fmt_dur(eng.study_secs())}")
        if hasattr(self, "pause_btn") and self.pause_btn.winfo_exists():
            self.pause_btn.configure(text="▶  Reanudar" if eng.paused else "⏸  Pausar")

    def _toggle_pause(self):
        eng = self.app.engine
        eng.resume() if eng.paused else eng.pause()
        self._last_sec = -1
        self._update_running()

    def _skip(self):
        self.app.handle_events(self.app.engine.skip())
        self.render()

    def _finish(self):
        app = self.app
        if app.settings.get("confirm_stop"):
            if not confirm(app, "Terminar sesión",
                           f"Se guardará la sesión con {fmt_dur(app.engine.study_secs())} de estudio.",
                           "Terminar y guardar"):
                return
        app.finish_session()

    def _discard(self):
        if confirm(self.app, "Descartar sesión",
                   "La sesión en curso se borrará y no contará en tus estadísticas.", "Descartar", danger=True):
            self.app.discard_session()

    def _render_result(self):
        t, app = self.t, self.app
        res = app.last_result
        card = Card(self.main, t, pad=26)
        card.pack(fill="x", pady=(0, px(18)))
        c = card.inner
        if res.get("too_short"):
            Lbl(c, t, "Sesión demasiado corta", 15, "bold", anchor="w").pack(fill="x")
            WrapLabel(c, t, f"Duró {fmt_dur(res['seconds'])} y el mínimo para guardar es "
                            f"{fmt_dur(res['min'])}, así que no se registró. Puedes cambiar este valor en Ajustes.",
                      10, color=t.muted).pack(fill="x", pady=(px(8), 0))
        else:
            title = "¡Sesión completada!" if res.get("completed") else "Sesión guardada"
            Lbl(c, t, "✔ " + title, 16, "bold", color=t.success, anchor="w").pack(fill="x")
            st, en = dt.datetime.fromisoformat(res["start"]), dt.datetime.fromisoformat(res["end"])
            fmt = app.settings["time_format"]
            name = res.get("subject_name") or "Sin materia"
            grid = FlowGrid(c, min_col=160, gap=10, bg=t.surface)
            grid.pack(fill="x", pady=(px(14), 0))
            for label, value in (("Estudio real", fmt_dur(res["seconds"])), ("Materia", name),
                                 ("Horario", f"{fmt_clock(st, fmt)} → {fmt_clock(en, fmt)}"),
                                 ("Descansos", fmt_dur(res.get("break_seconds", 0)))):
                f = tk.Frame(grid, bg=t.surface)
                Lbl(f, t, label, 9, color=t.muted, anchor="w").pack(fill="x")
                Lbl(f, t, value, 13, "bold", anchor="w").pack(fill="x")
                grid.add(f)
        Btn(c, t, "Nueva sesión", self._new, "primary", size=11, pady=10).pack(fill="x", pady=(px(18), 0))

    def _new(self):
        self.app.last_result = None
        self.render()

    def _build_today_card(self):
        t = self.t
        card = Card(self.page, t, pad=24)
        card.pack(fill="x")
        c = card.inner
        head = tk.Frame(c, bg=t.surface)
        head.pack(fill="x")
        Lbl(head, t, "Hoy", 12, "bold").pack(side="left")
        self.today_goal_l = Lbl(head, t, "", 9, color=blend(t.muted, t.surface, 0.2))
        self.today_goal_l.pack(side="right")
        self.today_total_l = Lbl(c, t, "0 min", 26, "bold", anchor="w")
        self.today_total_l.pack(fill="x", pady=(px(8), px(10)))
        self.today_bar = ProgressBar(c, t, 0, height=10, bg=t.surface)
        self.today_bar.pack(fill="x")
        self.today_extra_l = WrapLabel(c, t, "", 9, color=blend(t.muted, t.surface, 0.3))
        self.today_extra_l.pack(fill="x", pady=(px(14), 0))

    def _update_today(self):
        app, t = self.app, self.t
        if not self.today_total_l.winfo_exists():
            return
        today = app.today()
        st = app.get_stats(ALL, live=False)
        live = app.engine.study_secs() if app.engine.active else 0.0
        total = st.total(today) + live
        goal = int(app.settings.get("daily_goal_min", 0)) * 60
        self.today_total_l.configure(text=fmt_dur(total))
        if goal:
            self.today_bar.set(total / goal, t.success if total >= goal else t.accent)
            self.today_goal_l.configure(text=f"Meta: {fmt_dur(goal)}  ·  {min(100, total / goal * 100):.0f}%")
        else:
            self.today_bar.set(0)
            self.today_goal_l.configure(text="Sin meta diaria")
        rep = st.day_report(today)
        n = rep["sessions"] + (1 if app.engine.active else 0)
        streak = st.streak(today)
        if app.engine.active and streak == 0 and total >= 60:
            streak = 1
        fmt = app.settings["time_format"]
        parts = [f"{n} {'sesión' if n == 1 else 'sesiones'}"]
        first = rep["first"]
        if first is None and app.engine.active:
            first = app.engine.started_at
        elif first and app.engine.active:
            first = min(first, app.engine.started_at)
        if first:
            parts.append(f"primera a las {fmt_clock(first, fmt)}")
        parts.append(f"racha de {streak} {'día' if streak == 1 else 'días'}")
        self.today_extra_l.configure(text="  ·  ".join(parts))
