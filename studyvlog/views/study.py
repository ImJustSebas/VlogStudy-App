import datetime as dt
import random
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, ComboBox, FluentIcon, LineEdit, PrimaryPushButton, PushButton,
                            SegmentedWidget, StrongBodyLabel, SubtitleLabel, SwitchButton, TitleLabel,
                            setCustomStyleSheet)

from ..charts import Ring
from ..stats import ALL
from ..theme import SUBJECT_COLORS, pal
from ..util import date_long, fmt_clock, fmt_dur, fmt_hms
from ..widgets import (Card, ColorDot, FlowGrid, Heading, Meter, Stepper, ask_text, colored, confirm, display,
                       info, muted)
from .base import BaseView, set_combo
from .tasks import TaskList

MODES = [("pomodoro", "Pomodoro"), ("timer", "Temporizador"), ("stopwatch", "Cronómetro")]
MODE_NAMES = {"pomodoro": "Pomodoro", "timer": "Temporizador", "stopwatch": "Cronómetro", "manual": "Manual"}
PAUSE_TEXT = {
    "idle": "Pausado por inactividad: ese tiempo no se ha contado",
    "suspend": "El equipo se suspendió: ese tiempo no se ha contado",
    "wait": "Esperando a que reanudes",
    "manual": "En pausa",
}
MODE_HELP = {
    "pomodoro": "Ciclos de trabajo y descanso. Al terminar el último ciclo la sesión se guarda sola.",
    "timer": "Estudio continuo durante el tiempo que elijas. Al llegar a cero la sesión se guarda sola.",
    "stopwatch": "Sin límite: tú decides cuándo parar. Al detenerlo se guarda lo que duró.",
}


class StudyView(BaseView):
    def __init__(self, app):
        super().__init__(app, "study")
        self.state, self._last_sec = None, -1
        self.subject_id = None
        self.mode = app.settings.get("last_mode", "pomodoro")
        if self.mode not in MODE_NAMES:
            self.mode = "pomodoro"
        self.spins, self.ring = {}, None
        self.goal = ""
        self.exp_spins = {}
        self.heading = Heading("Estudiar", date_long(app.today()))
        self.v.addWidget(self.heading)
        self.main_w = QWidget()
        self.main = QVBoxLayout(self.main_w)
        self.main.setContentsMargins(0, 0, 0, 0)
        self.main.setSpacing(16)
        self.v.addWidget(self.main_w)
        self._build_today_card()
        self.v.addStretch(1)
        self.render()

    def signature(self):
        # Sin los cambios de la base (el registro de actividad escribe sin parar) ni el análisis, que solo
        # afecta a la pantalla de resultado.
        _changes, rev, settings, analysis, analyzing, today, active, result, dark, accent = super().signature()
        shown = (analysis, analyzing) if self.app.last_result else None
        return rev, settings, shown, today, active, result, dark, accent

    def reload(self):
        self.heading.sub.setText(date_long(self.app.today()))
        self.render()

    def render(self):
        eng = self.app.engine
        before = self.state
        self.clear(self.main)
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
        if before is not None and before != self.state:
            self.set_scroll(0)
            self.animate_content()

    def refresh_live(self):
        sec = int(time.time())
        if sec == self._last_sec:
            return
        self._last_sec = sec
        if self.state == "running" and self.app.engine.active:
            self._update_running()
        self._update_today()

    def _subject_options(self):
        return [(None, "Sin materia")] + [(s["id"], s["name"]) for s in self.app.store.data["subjects"]]

    def _render_setup(self):
        app = self.app
        self.start_btn = None
        card = Card(pad=24)
        self.main.addWidget(card)
        card.add(SubtitleLabel("Nueva sesión"))
        ids = [s["id"] for s in app.store.data["subjects"]]
        last = app.settings.get("last_subject")
        if self.subject_id not in ids:
            self.subject_id = last if last in ids else (ids[0] if ids else None)

        card.add(muted("Materia", wrap=False))
        row = QHBoxLayout()
        self.subject_sel = ComboBox()
        self.subject_sel.setMinimumWidth(240)
        set_combo(self.subject_sel, self._subject_options(), self.subject_id)
        self.subject_sel.currentIndexChanged.connect(lambda _: self._on_subject(self.subject_sel.currentData()))
        row.addWidget(self.subject_sel)
        add = PushButton(FluentIcon.ADD, "Nueva materia")
        add.clicked.connect(self._quick_subject)
        row.addWidget(add)
        row.addStretch(1)
        card.v.addLayout(row)
        if not ids:
            card.add(muted("Crea materias para saber cuánto tiempo dedicas a cada una en tus estadísticas."))

        card.v.addSpacing(8)
        card.add(muted("Objetivo de esta sesión", wrap=False))
        goal = LineEdit()
        goal.setPlaceholderText("Por ejemplo: terminar los ejercicios del tema 3 (opcional)")
        goal.setText(self.goal)
        goal.textChanged.connect(lambda text: setattr(self, "goal", text))
        card.add(goal)
        card.v.addSpacing(8)
        self.task_list = TaskList(app, self.subject_id)
        card.add(self.task_list)

        card.v.addSpacing(8)
        card.add(muted("Modo", wrap=False))
        seg = SegmentedWidget()
        for key, label in MODES:
            seg.addItem(key, label, lambda _=False, k=key: self._on_mode(k))
        seg.setCurrentItem(self.mode)
        srow = QHBoxLayout()
        srow.addWidget(seg)
        srow.addStretch(1)
        card.v.addLayout(srow)
        self.help_l = muted(MODE_HELP[self.mode])
        card.add(self.help_l)
        self.params_w = QWidget()
        self.params = QVBoxLayout(self.params_w)
        self.params.setContentsMargins(0, 0, 0, 0)
        self.params.setSpacing(2)
        card.add(self.params_w)
        self._build_params()
        self.start_btn = PrimaryPushButton(FluentIcon.PLAY_SOLID if hasattr(FluentIcon, "PLAY_SOLID") else FluentIcon.PLAY,
                                           "Empezar a estudiar")
        self.start_btn.setFixedHeight(48)
        pill = "PrimaryPushButton{border-radius:24px;font-size:15px}"
        setCustomStyleSheet(self.start_btn, pill, pill)
        self.start_btn.clicked.connect(self._start)
        card.v.addSpacing(10)
        card.add(self.start_btn)
        self._validate()

    def _on_subject(self, subject_id):
        self.subject_id = subject_id
        self.task_list.set_subject(subject_id)

    def _on_mode(self, m):
        self.mode = m
        self.help_l.setText(MODE_HELP[m])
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

    def _build_params(self):
        s = self.app.settings
        self.clear(self.params)
        self.spins = {}
        self.exp_spins = {}
        if self.mode == "stopwatch":
            return
        grid = FlowGrid(min_col=150, gap=14)
        if self.mode == "pomodoro":
            p = s["pomodoro"]
            specs = [("work", "Trabajo (min)", p["work"], 1, 240, 5), ("break", "Descanso (min)", p["break"], 0, 120, 1),
                     ("cycles", "Repeticiones", p["cycles"], 1, 24, 1)]
        else:
            p = s["timer"]
            specs = [("hours", "Horas", p["hours"], 0, 23, 1), ("minutes", "Minutos", p["minutes"], 0, 59, 5)]
        for key, label, val, lo, hi, step in specs:
            box = QWidget()
            lay = QVBoxLayout(box)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.setSpacing(4)
            lay.addWidget(CaptionLabel(label))
            sp = Stepper()
            sp.setRange(lo, hi)
            sp.setSingleStep(step)
            sp.setValue(val)
            sp.setMinimumWidth(140)
            sp.valueChanged.connect(lambda _: self._summary())
            lay.addWidget(sp)
            self.spins[key] = sp
            grid.add(box)
        self.params.addWidget(grid)
        if self.mode == "pomodoro":
            self._build_experiment()
        self.summary_l = BodyLabel("")
        self.summary_l2 = muted("")
        self.params.addSpacing(8)
        self.params.addWidget(self.summary_l)
        self.params.addWidget(self.summary_l2)
        self._summary()

    def _build_experiment(self):
        exp = self.app.settings["experiment"]
        row = QHBoxLayout()
        row.addWidget(BodyLabel("Modo experimento"))
        self.exp_switch = SwitchButton()
        self.exp_switch.setOnText("Sí")
        self.exp_switch.setOffText("No")
        self.exp_switch.setChecked(bool(exp["enabled"]))
        row.addWidget(self.exp_switch)
        row.addStretch(1)
        self.params.addSpacing(8)
        self.params.addLayout(row)
        self.params.addWidget(muted("Alterna al azar entre dos descansos para descubrir cuál te funciona mejor."))
        self.exp_box = QWidget()
        lay = QHBoxLayout(self.exp_box)
        lay.setContentsMargins(0, 0, 0, 0)
        for key, label in (("a", "Descanso A (min)"), ("b", "Descanso B (min)")):
            col = QVBoxLayout()
            col.addWidget(CaptionLabel(label))
            sp = Stepper()
            sp.setRange(1, 120)
            sp.setValue(exp[key])
            sp.setMinimumWidth(140)
            sp.valueChanged.connect(lambda _: self._summary())
            col.addWidget(sp)
            self.exp_spins[key] = sp
            lay.addLayout(col)
        lay.addStretch(1)
        self.params.addWidget(self.exp_box)
        self.exp_box.setVisible(bool(exp["enabled"]))
        self.spins["break"].setEnabled(not exp["enabled"])
        self.exp_switch.checkedChanged.connect(self._on_experiment)

    def _on_experiment(self, on):
        self.app.settings["experiment"]["enabled"] = bool(on)
        self.exp_box.setVisible(bool(on))
        self.spins["break"].setEnabled(not on)
        self._summary()

    def _experimenting(self):
        return self.mode == "pomodoro" and bool(self.exp_spins) and bool(self.app.settings["experiment"]["enabled"])

    def _cfg(self):
        return {k: sp.value() for k, sp in self.spins.items()}

    def _summary(self):
        if self.mode == "stopwatch" or not self.spins or not hasattr(self, "summary_l"):
            return
        cfg = self._cfg()
        if self.mode == "pomodoro":
            w, b, n = cfg["work"], cfg["break"], cfg["cycles"]
            total_study = w * n * 60
            self.summary_l.setText(f"Estudio total: {fmt_dur(total_study)}")
            if self._experimenting():
                x, y = self.exp_spins["a"].value(), self.exp_spins["b"].value()
                self.summary_l2.setText(f"Descanso de esta sesión: {x} o {y} min, elegido al azar"
                                        if x != y else "Elige dos descansos distintos")
            else:
                self.summary_l2.setText(f"Con descansos: {fmt_dur(total_study + b * (n - 1) * 60)}")
        else:
            mins = cfg["hours"] * 60 + cfg["minutes"]
            self.summary_l.setText(f"Duración: {fmt_dur(mins * 60)}" if mins else "Elige al menos 1 minuto")
            self.summary_l2.setText("")
        self._validate()

    def _validate(self):
        if not getattr(self, "start_btn", None):
            return
        ok = True
        if self.mode == "timer" and self.spins:
            cfg = self._cfg()
            ok = cfg["hours"] * 60 + cfg["minutes"] > 0
        if self._experimenting():
            ok = self.exp_spins["a"].value() != self.exp_spins["b"].value()
        self.start_btn.setEnabled(ok)

    def _start(self):
        app = self.app
        cfg = self._cfg()
        subject = app.store.subject(self.subject_id)
        s = app.settings
        s["last_mode"], s["last_subject"] = self.mode, self.subject_id
        if self.mode == "pomodoro":
            s["pomodoro"] = {"work": cfg["work"], "break": cfg["break"], "cycles": cfg["cycles"]}
            if self._experimenting():
                self._draw_break(cfg)
        elif self.mode == "timer":
            s["timer"] = {"hours": cfg["hours"], "minutes": cfg["minutes"]}
        app.store.save_settings()
        try:
            app.start_session(self.mode, subject, cfg, goal=self.goal)
        except ValueError as e:
            info(app, "No se pudo empezar", str(e))
            return
        self.goal = ""
        self.render()

    def _draw_break(self, cfg):
        exp = self.app.settings["experiment"]
        pair = [self.exp_spins["a"].value(), self.exp_spins["b"].value()]
        exp["a"], exp["b"] = pair
        queue = exp.get("queue") or []
        if not queue or any(x not in pair for x in queue):
            queue = random.sample(pair, 2)
        cfg["break"] = queue.pop(0)
        cfg["experiment"] = pair
        exp["queue"] = queue
        self.app.store.save_settings()

    def _render_running(self):
        app = self.app
        eng = app.engine
        card = Card(pad=24)
        self.main.addWidget(card)
        name = (eng.subject or {}).get("name") or "Sin materia"
        color = (eng.subject or {}).get("color") or pal().muted
        head = QHBoxLayout()
        head.addWidget(ColorDot(color, 14))
        head.addWidget(StrongBodyLabel(name))
        head.addStretch(1)
        self.mode_l = CaptionLabel("")
        head.addWidget(self.mode_l)
        card.v.addLayout(head)
        if eng.goal:
            card.add(muted(f"Objetivo: {eng.goal}"))
        self.ring = Ring(300)
        card.add(self.ring)
        self.info_l = muted("", wrap=False)
        self.info_l.setAlignment(Qt.AlignCenter)
        card.add(self.info_l)
        grid = FlowGrid(min_col=170, gap=10)
        self.pause_btn = PushButton(FluentIcon.PAUSE, "Pausar")
        self.pause_btn.clicked.connect(self._toggle_pause)
        grid.add(self.pause_btn)
        if eng.mode == "pomodoro" and len(eng.phases) > 1:
            skip = PushButton(FluentIcon.SKIP_FORWARD, "Saltar fase")
            skip.clicked.connect(self._skip)
            grid.add(skip)
        fin = PrimaryPushButton(FluentIcon.ACCEPT, "Terminar y guardar")
        fin.clicked.connect(self._finish)
        grid.add(fin)
        dis = PushButton(FluentIcon.DELETE, "Descartar")
        dis.clicked.connect(self._discard)
        grid.add(dis)
        card.add(grid)
        card.add(TaskList(app, (eng.subject or {}).get("id"), eng.sid))
        self._update_running()

    def _update_running(self):
        c, eng = pal(), self.app.engine
        if not self.ring:
            return
        kind = eng.phases[eng.idx][0]
        rem = eng.remaining()
        if eng.mode == "stopwatch":
            secs = eng.study_secs()
            main, prog = fmt_hms(secs), (secs % 60) / 60.0
            sub, color = ("En pausa" if eng.paused else "Estudiando"), c.accent
        else:
            main = fmt_hms(rem if rem is not None else 0)
            prog = eng.progress()
            sub, color = ("Descanso", c.success) if kind == "break" else ("Trabajo", c.accent)
            if eng.mode == "pomodoro" and kind == "work":
                sub += f"  ·  ciclo {eng.cycle_index}/{eng.cycles_total}"
            if eng.paused:
                sub += "  ·  en pausa"
        self.ring.update_state(prog, main, sub, color if not eng.paused else c.muted, eng.paused)
        self.mode_l.setText(MODE_NAMES[eng.mode])
        start = fmt_clock(eng.started_at, self.app.settings["time_format"])
        text = f"Inicio {start}  ·  Estudiado en esta sesión: {fmt_dur(eng.study_secs())}"
        if eng.paused and eng.pause_open:
            elapsed = (dt.datetime.now() - eng.pause_open[0]).total_seconds()
            text += f"\n{PAUSE_TEXT[eng.pause_reason()]}  ·  {fmt_hms(elapsed)}"
        self.info_l.setText(text)
        self.pause_btn.setText("Reanudar" if eng.paused else "Pausar")
        self.pause_btn.setIcon(FluentIcon.PLAY if eng.paused else FluentIcon.PAUSE)

    def _toggle_pause(self):
        eng = self.app.engine
        if eng.paused:
            eng.resume()
        else:
            self.app.handle_events(eng.pause())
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
        if app.engine.active:
            app.finish_session()

    def _discard(self):
        if confirm(self.app, "Descartar sesión",
                   "La sesión en curso no aparecerá en tu historial ni sumará a tus totales.", "Descartar",
                   danger=True) and self.app.engine.active:
            self.app.discard_session()

    def _render_result(self):
        app = self.app
        res = app.last_result
        card = Card(pad=24)
        self.main.addWidget(card)
        if res.get("too_short"):
            card.add(SubtitleLabel("Sesión demasiado corta"))
            card.add(muted(f"Duró {fmt_dur(res['seconds'])} y el mínimo es {fmt_dur(res['min'])}, así que no suma "
                           "a tus totales. Puedes cambiar este valor en Ajustes."))
        else:
            title = "¡Sesión completada!" if res.get("completed") else "Sesión guardada"
            card.add(colored(SubtitleLabel(title), pal().success))
            st, en = dt.datetime.fromisoformat(res["start"]), dt.datetime.fromisoformat(res["end"])
            fmt = app.settings["time_format"]
            grid = FlowGrid(min_col=170, gap=12)
            for label, value in (("Estudio real", fmt_dur(res["seconds"])),
                                 ("Materia", res.get("subject_name") or "Sin materia"),
                                 ("Horario", f"{fmt_clock(st, fmt)} → {fmt_clock(en, fmt)}"),
                                 ("Descansos", fmt_dur(res.get("break_seconds", 0))),
                                 ("En pausa", fmt_dur(sum(p[1] for p in res.get("pauses", ()))))):
                box = QWidget()
                lay = QVBoxLayout(box)
                lay.setContentsMargins(0, 0, 0, 0)
                lay.setSpacing(0)
                lay.addWidget(CaptionLabel(label))
                lay.addWidget(StrongBodyLabel(value))
                grid.add(box)
            card.add(grid)
            self._add_feedback(card, res)
        btn = PrimaryPushButton(FluentIcon.ADD, "Nueva sesión")
        btn.clicked.connect(self._new)
        card.add(btn)

    def _add_feedback(self, card, res):
        tip = res.get("tip") or ("Analizando tu sesión…" if self.app.analyzing else None)
        if tip:
            card.add(StrongBodyLabel("Recomendación"))
            label = BodyLabel(tip)
            label.setWordWrap(True)
            card.add(label)
        scale = [(n, str(n)) for n in range(1, 6)]
        questions = [("focus", "¿Qué tan concentrado estuviste? (1 poco, 5 mucho)", scale),
                     ("fatigue", "¿Qué tan cansado terminaste? (1 nada, 5 mucho)", scale)]
        if res.get("goal"):
            questions.append(("goal", f"¿Cumpliste tu objetivo? «{res['goal']}»",
                              [("yes", "Sí"), ("partial", "En parte"), ("no", "No")]))
        rating = res.get("rating") or {}
        for key, text, options in questions:
            card.add(muted(text))
            seg = SegmentedWidget()
            for value, label in options:
                seg.addItem(str(value), label,
                            lambda _=False, k=key, v=value, sid=res["id"]: self.app.rate_session(sid, k, v))
            if key in rating:
                seg.setCurrentItem(str(rating[key]))
            row = QHBoxLayout()
            row.addWidget(seg)
            row.addStretch(1)
            card.v.addLayout(row)

    def _new(self):
        self.app.last_result = None
        self.render()

    def _build_today_card(self):
        card = Card(pad=22)
        self.v.addWidget(card)
        head = QHBoxLayout()
        head.addWidget(StrongBodyLabel("Hoy"))
        head.addStretch(1)
        self.today_goal_l = CaptionLabel("")
        head.addWidget(self.today_goal_l)
        card.v.addLayout(head)
        self.today_total_l = display(TitleLabel("0 min"), 34, tracking=-0.6)
        card.add(self.today_total_l)
        self.today_bar = Meter(0, height=10)
        card.add(self.today_bar)
        self.today_extra_l = muted("")
        card.add(self.today_extra_l)

    def _update_today(self):
        app, c = self.app, pal()
        today = app.today()
        st = app.get_stats(ALL, live=False)
        live = app.engine.study_secs() if app.engine.active else 0.0
        total = st.total(today) + live
        goal = int(app.settings.get("daily_goal_min", 0)) * 60
        self.today_total_l.setText(fmt_dur(total))
        if goal:
            self.today_bar.set(total / goal, c.success if total >= goal else c.accent)
            self.today_goal_l.setText(f"Meta: {fmt_dur(goal)}  ·  {min(100, total / goal * 100):.0f}%")
        else:
            self.today_bar.set(0)
            self.today_goal_l.setText("Sin meta diaria")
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
        self.today_extra_l.setText("  ·  ".join(parts))
