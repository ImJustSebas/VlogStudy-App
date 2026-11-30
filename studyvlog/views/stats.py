import datetime as dt
import sys
import time
from collections import defaultdict

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, ComboBox, FluentIcon, LineEdit, MessageBoxBase, PushButton,
                            SegmentedWidget, StrongBodyLabel, SubtitleLabel, TitleLabel,
                            TransparentToolButton)
from qfluentwidgets.components.date_time.calendar_view import CalendarView

from .. import motion
from ..analysis import PART_NAMES, focus_summary
from ..categories import IGNORE, NAMES, Classifier
from ..charts import BarChart, MonthHeatmap, TimelineChart
from ..stats import (ALL, PAUSE_KEYS, add_hours, day_insights, habits_for_day, habits_for_range, period_bounds,
                     range_insights, shift_anchor)
from ..theme import blend, pal
from ..timeengine import manual_record
from ..util import (DIAS, DIAS_CORTOS, add_months, date_long, date_short, fmt_clock, fmt_delta, fmt_dur,
                    fmt_hour_label, month_label, pct_delta)
from ..widgets import (Card, ColorDot, FlowGrid, Meter, SplitBar, StatCard, Stepper, bullet, colored, confirm,
                       display, muted)
from .base import BaseView, set_combo
from .study import MODE_NAMES

KINDS = [("day", "Día"), ("week", "Semana"), ("month", "Mes"), ("total", "Total")]


class DateDialog(MessageBoxBase):
    def __init__(self, parent, initial):
        super().__init__(parent)
        self.picked = None
        self.viewLayout.addWidget(SubtitleLabel("Elegir fecha"))
        self.cal = CalendarView()
        self.cal.setDate(QDate(initial.year, initial.month, initial.day))
        self.cal.dateChanged.connect(self._chosen)
        self.viewLayout.addWidget(self.cal)
        self.yesButton.setText("Hoy")
        self.cancelButton.setText("Cancelar")

    def _chosen(self, qd):
        self.picked = dt.date(qd.year(), qd.month(), qd.day())
        self.accept()

    def validate(self):
        self.picked = dt.date.today()
        return True


def pick_date(parent, initial):
    d = DateDialog(parent, initial)
    d.exec()
    return d.picked


class ManualDialog(MessageBoxBase):
    def __init__(self, app, day):
        super().__init__(app)
        self.app, self.day = app, min(day, app.today())
        self.record = None
        self.viewLayout.addWidget(SubtitleLabel("Agregar sesión manual"))
        self.viewLayout.addWidget(muted("Para anotar estudio que no registraste. Se muestra aparte como no verificado y no suma a tus totales."))
        self.viewLayout.addWidget(CaptionLabel("Fecha"))
        self.date_btn = PushButton("")
        self.date_btn.clicked.connect(self._choose)
        self.viewLayout.addWidget(self.date_btn)
        self.viewLayout.addWidget(CaptionLabel("Hora de inicio (HH:MM)"))
        self.start_f = LineEdit()
        self.start_f.setText("18:00")
        self.viewLayout.addWidget(self.start_f)
        self.viewLayout.addWidget(CaptionLabel("Duración (min)"))
        self.dur = Stepper()
        self.dur.setRange(1, 720)
        self.dur.setSingleStep(5)
        self.dur.setValue(30)
        self.viewLayout.addWidget(self.dur)
        self.viewLayout.addWidget(CaptionLabel("Materia"))
        self.sel = ComboBox()
        set_combo(self.sel, [(None, "Sin materia")] + [(s["id"], s["name"]) for s in app.store.data["subjects"]],
                  app.settings.get("last_subject"))
        self.viewLayout.addWidget(self.sel)
        self.err = CaptionLabel("")
        colored(self.err, pal().danger)
        self.viewLayout.addWidget(self.err)
        self.yesButton.setText("Guardar")
        self.cancelButton.setText("Cancelar")
        self.widget.setMinimumWidth(380)
        self._show_day()

    def _show_day(self):
        self.date_btn.setText(date_long(self.day))

    def _choose(self):
        d = pick_date(self.app, self.day)
        if d:
            self.day = min(d, self.app.today())
            self._show_day()

    def validate(self):
        try:
            hh, mm = self.start_f.text().replace(".", ":").split(":")
            start = dt.datetime.combine(self.day, dt.time(int(hh), int(mm)))
        except ValueError:
            self.err.setText("La hora debe tener formato HH:MM (por ejemplo 18:30).")
            return False
        if start > dt.datetime.now():
            self.err.setText("La sesión no puede empezar en el futuro.")
            return False
        self.record = manual_record(self.app.store.subject(self.sel.currentData()), start, self.dur.value())
        return True


class StatsView(BaseView):
    def __init__(self, app):
        super().__init__(app, "stats")
        self.ui = app.__dict__.setdefault("stats_ui", {"kind": "day", "anchor": app.today(), "flt": ALL})
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(28, 20, 28, 6)
        tl.setSpacing(10)
        tl.addWidget(display(TitleLabel("Estadísticas"), 32, QFont.Bold, -0.6))
        ctl = QHBoxLayout()
        self.seg = SegmentedWidget()
        for k, label in KINDS:
            self.seg.addItem(k, label, lambda _=False, kk=k: self._on_kind(kk))
        self.seg.setCurrentItem(self.ui["kind"])
        ctl.addWidget(self.seg)
        self.subject_sel = ComboBox()
        self.subject_sel.setMinimumWidth(190)
        set_combo(self.subject_sel, self._subject_options(), self.ui["flt"])
        self.subject_sel.currentIndexChanged.connect(lambda _: self._on_subject(self.subject_sel.currentData()))
        ctl.addWidget(self.subject_sel)
        ctl.addStretch(1)
        self.updated_l = CaptionLabel("")
        ctl.addWidget(self.updated_l)
        tl.addLayout(ctl)
        nav = QHBoxLayout()
        self.prev_btn = TransparentToolButton(FluentIcon.LEFT_ARROW)
        self.prev_btn.clicked.connect(lambda: self._shift(-1))
        self.label_btn = PushButton("")
        self.label_btn.clicked.connect(self._pick)
        self.next_btn = TransparentToolButton(FluentIcon.RIGHT_ARROW)
        self.next_btn.clicked.connect(lambda: self._shift(1))
        self.today_btn = PushButton("Hoy")
        self.today_btn.clicked.connect(self._today)
        for w in (self.prev_btn, self.label_btn, self.next_btn, self.today_btn):
            nav.addWidget(w)
        nav.addStretch(1)
        tl.addLayout(nav)
        self.outer.insertWidget(0, top)
        self._pending = None
        self.body_w, self.body = self._new_body()
        self.v.addWidget(self.body_w)
        self.v.addStretch(1)

    def _new_body(self):
        w = QWidget(self.page)
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(16)
        return w, layout

    def entrance_blocks(self):
        items = (self.body.itemAt(i).widget() for i in range(self.body.count()))
        return [w for w in items if w is not None]

    def _subject_options(self):
        meta = self.app.subject_meta()
        used = {s.get("subject_id") for s in self.app.store.data["sessions"]}
        opts = [(ALL, "Todas las materias")]
        for s in self.app.store.data["subjects"]:
            opts.append((s["id"], s["name"]))
        for sid in used:
            if sid and not any(o[0] == sid for o in opts):
                opts.append((sid, meta[sid][0] + " (borrada)"))
        if None in used or not used:
            opts.append((None, "Sin materia"))
        return opts

    def _change(self, dx=0):
        self.refresh()
        self.animate_content(dx, 0 if dx else 26)

    def _on_kind(self, k):
        self.ui["kind"] = k
        self._change()

    def _on_subject(self, v):
        self.ui["flt"] = v
        self._change()

    def _shift(self, n):
        self.ui["anchor"] = shift_anchor(self.ui["kind"], self.ui["anchor"], n)
        self._change(60 if n > 0 else -60)

    def _today(self):
        self.ui["anchor"] = self.app.today()
        self._change()

    def _pick(self):
        if self.ui["kind"] == "total":
            return
        d = pick_date(self.app, self.ui["anchor"])
        if d:
            self.ui["anchor"] = min(d, self.app.today())
            self._change()

    def signature(self):
        live = int(time.monotonic() / 30) if self.app.engine.active else 0
        return super().signature() + (self.ui["kind"], self.ui["anchor"], self.ui["flt"], self.app.width() < 860,
                                      live)

    def reload(self):
        set_combo(self.subject_sel, self._subject_options(), self.ui["flt"])
        self.ui["flt"] = self.subject_sel.currentData()
        self.seg.setCurrentItem(self.ui["kind"])
        if self.ui["anchor"] > self.app.today() and self.ui["kind"] != "total":
            self.ui["anchor"] = self.app.today()
        self.refresh()

    def _set_label(self, kind, a, b, today):
        short = self.app.width() < 860
        if kind == "day":
            if short:
                txt = f"{DIAS_CORTOS[a.weekday()]} {date_short(a)} {a.year}"
            else:
                txt = "Hoy · " + date_long(a) if a == today else date_long(a)
        elif kind == "week":
            txt = f"{date_short(a)} – {date_short(b)} {b.year}"
            if a <= today <= b and not short:
                txt = "Esta semana · " + txt
        elif kind == "month":
            txt = month_label(a)
        else:
            txt = "Todo el historial"
        self.label_btn.setText(txt)
        total = kind == "total"
        for btn in (self.prev_btn, self.next_btn, self.today_btn, self.label_btn):
            btn.setEnabled(not total)
        if not total:
            self.next_btn.setEnabled(b < today)

    def refresh(self, keep_scroll=False):
        app = self.app
        self._discard_pending()
        old = None
        if keep_scroll and self.body.count():
            # Actualización en segundo plano: se prepara oculta y se intercambia al terminar, sin parpadeos.
            old = self.body_w, self.body
        else:
            self.clear(self.body)
        today = app.today()
        stats = app.get_stats(self.ui["flt"])
        kind, anchor = self.ui["kind"], self.ui["anchor"]
        a, b = period_bounds(kind, anchor, app.settings["week_start"], stats.first_day or today)
        self._set_label(kind, a, b, today)
        self.updated_l.setText(f"Actualizado a las {dt.datetime.now().strftime('%H:%M:%S')}")
        self.mark_fresh()
        steps = self._day(stats, anchor, today) if kind == "day" else self._range(stats, kind, a, b, today)
        steps = self._guard(steps, quiet=old is not None)
        if old is None:
            self.set_scroll(0)
            self.build_steps(steps, enough=lambda: self.filled(self.body))
        else:
            new = self._new_body()
            new[0].hide()
            self._pending = new
            self.build_steps(self._into(new, old, steps), enough=lambda: True, done=lambda: self._swap(new))

    def _guard(self, steps, quiet):
        while True:
            try:
                if quiet:
                    with motion.quiet():
                        next(steps)
                else:
                    next(steps)
            except StopIteration:
                return
            except Exception:
                self.app._report_exception(*sys.exc_info())
                self.body.addWidget(colored(BodyLabel("No se pudieron calcular las estadísticas de este periodo."),
                                            pal().danger))
                return
            yield

    def _into(self, new, old, steps):
        """Ejecuta cada paso escribiendo en el contenido nuevo sin dejar de mostrar el anterior."""
        while True:
            self.body_w, self.body = new
            try:
                next(steps)
            except StopIteration:
                return
            finally:
                self.body_w, self.body = old
            yield

    def _swap(self, new):
        y = self.scroll_pos()
        self.setUpdatesEnabled(False)
        old_w = self.body_w
        self.v.replaceWidget(old_w, new[0])
        self.body_w, self.body = new
        self._pending = None
        old_w.hide()
        old_w.deleteLater()
        new[0].show()
        motion.settle(self)
        self.set_scroll(y)
        self.setUpdatesEnabled(True)

    def _discard_pending(self):
        self._job += 1
        if self._pending:
            self._pending[0].deleteLater()
            self._pending = None

    def card(self, title, sub=None, pad=20):
        c = Card(pad=pad)
        if title:
            c.title(title, sub)
        self.body.addWidget(c)
        return c

    def cards_grid(self, min_col=210):
        g = FlowGrid(min_col=min_col, gap=14)
        self.body.addWidget(g)
        return g

    def dot_row(self, card, color, left, right):
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(ColorDot(color, 12))
        row.addWidget(BodyLabel(left))
        row.addStretch(1)
        row.addWidget(StrongBodyLabel(right))
        card.v.addLayout(row)

    def bar_row(self, card, label, value_text, ratio, color):
        row = QHBoxLayout()
        row.addWidget(BodyLabel(label))
        row.addStretch(1)
        row.addWidget(StrongBodyLabel(value_text))
        card.v.addLayout(row)
        card.add(Meter(ratio, color, 8))

    def insights_card(self, lines):
        if not self.app.settings["show_insights"] or not lines:
            return
        c = self.card("Lo que dicen tus datos")
        for line in lines:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(bullet(pal().accent), 0, Qt.AlignTop)
            lab = BodyLabel(line)
            lab.setWordWrap(True)
            row.addWidget(lab, 1)
            c.v.addLayout(row)

    def breakdown(self, card, by_subject):
        meta = self.app.subject_meta()
        c = pal()
        total = sum(by_subject.values())
        if total <= 0:
            card.add(muted("Sin datos de estudio en este periodo"))
            return
        items = sorted(by_subject.items(), key=lambda kv: -kv[1])
        card.add(SplitBar([(meta.get(sid, ("", c.muted))[1] or c.muted, v) for sid, v in items], 12))
        for sid, secs in items:
            name, color = meta.get(sid, ("Materia borrada", c.muted))
            self.dot_row(card, color or c.muted, name, f"{fmt_dur(secs)}  ·  {secs / total * 100:.0f}%")
            card.add(Meter(secs / items[0][1], color or c.accent, 6))

    def habits_card(self, rep_rows=None, day_rows=None):
        app = self.app
        if not app.settings["habits_enabled"]:
            return
        c = self.card("Hábitos")
        p = pal()
        if day_rows is not None:
            if not day_rows:
                c.add(muted("No tenías hábitos activos este día. Agrégalos en la sección Hábitos."))
            for h, state in day_rows:
                sym, col, txt = {"done": ("✔", p.success, "Hecho"), "missed": ("✘", p.danger, "Te faltó este hábito"),
                                 "pending": ("○", p.warn, "Pendiente hoy"), "future": ("○", p.muted, "")}[state]
                row = QHBoxLayout()
                row.addWidget(colored(StrongBodyLabel(sym), col))
                row.addWidget(BodyLabel(h["name"]))
                row.addStretch(1)
                row.addWidget(colored(CaptionLabel(txt), col))
                c.v.addLayout(row)
            return
        if not rep_rows:
            c.add(muted("Sin hábitos registrados en este periodo."))
            return
        for r in rep_rows:
            rate = r["done"] / max(r["due"], 1)
            self.bar_row(c, r["habit"]["name"], f"{r['done']}/{r['due']} días · {rate * 100:.0f}%", rate,
                         p.success if rate >= 0.8 else (p.warn if rate >= 0.5 else p.danger))
            if r["missed"]:
                shown = [f"{DIAS_CORTOS[d.weekday()]} {d.day}" for d in r["missed"][-8:]]
                more = f" (+{len(r['missed']) - 8})" if len(r["missed"]) > 8 else ""
                c.add(colored(muted("Faltó: " + ", ".join(shown) + more), p.danger))

    def hour_chart(self, slices):
        app, p = self.app, pal()
        if not app.settings["show_hour_chart"]:
            return
        c = self.card("¿A qué horas estudias?", "tiempo por hora del día")
        meta = app.subject_meta()
        by = defaultdict(lambda: [0.0] * 24)
        for s in slices:
            add_hours(by[s.subject_id], s.start, s.end)
        fmt = app.settings["time_format"]
        items = []
        for h in range(24):
            stack, tot = [], 0.0
            for sid, arr in by.items():
                if arr[h] > 0:
                    name, col = meta.get(sid, ("Materia", p.accent))
                    stack.append((col or p.accent, arr[h], name))
                    tot += arr[h]
            items.append({"label": fmt_hour_label(h, fmt), "stack": stack,
                          "tip": f"{fmt_clock(h * 60, fmt)} – {fmt_clock(((h + 1) % 24) * 60, fmt)}: {fmt_dur(tot)}"})
        c.add(BarChart(items, height=180))

    def sessions_card(self, a, b, limit=40, show_date=True):
        app = self.app
        if not app.settings["show_sessions"]:
            return
        meta = app.subject_meta()
        flt = self.ui["flt"]
        first, last = a.isoformat(), b.isoformat()
        rows = [s for s in app.store.data["sessions"]
                if first <= s["start"][:10] <= last and (flt == ALL or s.get("subject_id") == flt)]
        rows.sort(key=lambda s: s["start"], reverse=True)
        c = self.card("Sesiones", f"{len(rows)} en total" if rows else None)
        fmt = app.settings["time_format"]
        if not rows:
            c.add(muted("Aún no hay sesiones en este periodo."))
        for index, s in enumerate(rows[:limit]):
            if index and index % 4 == 0:
                yield
            st, en = dt.datetime.fromisoformat(s["start"]), dt.datetime.fromisoformat(s["end"])
            name, color = meta.get(s.get("subject_id"), (s.get("subject_name") or "Sin materia", pal().muted))
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(ColorDot(color or pal().muted, 12))
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(StrongBodyLabel(name))
            when = f"{date_short(st.date())} · " if show_date else ""
            notes = [f"{when}{fmt_clock(st, fmt)} – {fmt_clock(en, fmt)}", MODE_NAMES.get(s.get("mode"), "")]
            if s.get("mode") == "manual":
                notes.append("no verificada")
            paused = sum(x[1] for x in s.get("pauses") or ())
            if paused >= 60:
                notes.append(f"pausas {fmt_dur(paused)}")
            if "clock" in (s.get("flags") or ()):
                notes.append("⚠ reloj alterado")
            col.addWidget(CaptionLabel("  ·  ".join(notes)))
            row.addLayout(col, 1)
            row.addWidget(StrongBodyLabel(fmt_dur(s["seconds"])))
            rm = TransparentToolButton(FluentIcon.DELETE)
            rm.clicked.connect(lambda _=False, sid=s["id"]: self._delete(sid))
            row.addWidget(rm)
            c.v.addLayout(row)
        if len(rows) > limit:
            c.add(muted(f"Mostrando las {limit} más recientes."))
        btn = PushButton(FluentIcon.ADD, "Agregar sesión manual")
        btn.clicked.connect(lambda: self._manual(a if a == b else min(b, self.app.today())))
        brow = QHBoxLayout()
        brow.addWidget(btn)
        brow.addStretch(1)
        c.v.addLayout(brow)

    def _delete(self, sid):
        if confirm(self.app, "Borrar sesión", "Esta sesión se eliminará de tus estadísticas.", "Borrar", danger=True):
            self.app.store.delete_session(sid)
            self.app.request_analysis()
            self.refresh(keep_scroll=True)

    def focus_card(self, grid, a, b):
        if not self.app.settings["show_performance"]:
            return
        flt = self.ui["flt"]
        ids = [s["id"] for s in self.app.store.data["sessions"]
               if a.isoformat() <= s.get("date", s["start"][:10]) <= b.isoformat()
               and (flt == ALL or s.get("subject_id") == flt)]
        summary = focus_summary(self.app.analysis, ids)
        if not summary:
            return
        detail = " · ".join(f"{PART_NAMES[k]} {v:.0f}" for k, v in summary["parts"].items())
        grid.add(StatCard("Índice de enfoque", f"{summary['score']:.0f}/100", detail))

    def apps_card(self, a, b):
        app, p = self.app, pal()
        if not app.settings["show_apps"]:
            return
        eng = app.engine
        live = (eng.sid, (eng.subject or {}).get("id")) if eng.active else None
        classifier = Classifier(app.store.category_rules())
        items, by_category, music = defaultdict(float), defaultdict(float), 0.0
        # El total abarca todo: así se aprovecha el resumen ya calculado en segundo plano.
        span = (None, None) if self.ui["kind"] == "total" else (a, b)
        for r in app.store.usage_summary(*span, self.ui["flt"], live):
            category = classifier.category(r["app"], r["site"], r["kind"], r["subject_id"])
            if category == IGNORE:
                continue
            label = f"{r['site']} ({r['name']})" if r["site"] else r["name"]
            items[(label, category)] += r["secs"]
            by_category[category] += r["secs"]
            if r["music"]:
                music += r["secs"]
        total = sum(by_category.values())
        if total < 1:
            return
        colors = {"study": p.success, "neutral": p.muted, "distraction": p.danger, "game": p.warn}
        c = self.card("Apps y sitios", "durante tus sesiones")
        c.add(SplitBar([(colors[k], v) for k, v in by_category.items()], 12))
        for k, v in sorted(by_category.items(), key=lambda kv: -kv[1]):
            self.dot_row(c, colors[k], NAMES[k], f"{fmt_dur(v)}  ·  {v / total * 100:.0f}%")
        top = sorted(items.items(), key=lambda kv: -kv[1])[:12]
        for (label, category), secs in top:
            self.bar_row(c, label, fmt_dur(secs), secs / top[0][1], colors[category])
        if music >= 60:
            c.add(muted(f"Con Spotify sonando: {fmt_dur(music)} ({music / total * 100:.0f}% del tiempo registrado)."))

    def patterns_card(self):
        if not self.app.settings["show_performance"]:
            return
        c = self.card("Patrones detectados", "con todo tu historial")
        findings = (self.app.analysis or {}).get("findings")
        if not findings:
            c.add(muted("Analizando tus sesiones…"))
            return
        ready = sum(1 for f in findings if f["ready"])
        c.add(muted(f"{ready} de {len(findings)} listos. Cuanto más estudies, más se ajustan a ti."))
        for f in sorted(findings, key=lambda x: (not x["ready"], -x.get("progress", 0))):
            c.v.addSpacing(6)
            c.add(StrongBodyLabel(f["title"]))
            if f["ready"]:
                label = BodyLabel(f["text"])
                label.setWordWrap(True)
                c.add(label)
            else:
                c.add(muted(f["text"]))
                if f.get("progress") is not None:
                    c.add(Meter(f["progress"], None, 4))

    def _manual(self, day):
        d = ManualDialog(self.app, day)
        if d.exec() and d.record:
            self.app.store.add_session(d.record)
            self.refresh(keep_scroll=True)

    def _delta(self, cur, prev):
        if prev < 60:
            return "", None
        pct = pct_delta(cur, prev)
        if pct is None:
            return "", None
        return fmt_delta(pct), (pct >= 0)

    def _lost_card(self, rep):
        lost = sum(rep[k] for k in PAUSE_KEYS)
        return StatCard("Tiempo en pausa", fmt_dur(lost),
                        f"Descansos extra {fmt_dur(rep['pause_break'])} · estudio {fmt_dur(rep['pause_work'])} · "
                        f"ausente {fmt_dur(rep['idle'] + rep['suspended'])}")

    def _day(self, stats, day, today):
        app, p = self.app, pal()
        s = app.settings
        fmt = s["time_format"]
        rep = stats.day_report(day)
        goal = int(s["daily_goal_min"]) * 60
        prev = stats.total(day - dt.timedelta(days=1))
        insight_lines = day_insights(stats, day, today, goal, fmt)
        if not rep["first"]:
            c = self.card(None)
            row = QHBoxLayout()
            row.addWidget(CaptionLabel("Estudio real"))
            row.addStretch(1)
            row.addWidget(SubtitleLabel("0 min"))
            c.v.addLayout(row)
            c.add(muted(insight_lines[0] if insight_lines else "Sin estudio registrado."))
            if goal:
                c.add(Meter(0, p.accent, 8))
            insight_lines = insight_lines[1:]
        else:
            grid = self.cards_grid()
            total_card = StatCard("Estudio real", fmt_dur(rep["total"]), "", *self._delta(rep["total"], prev))
            if goal:
                ratio = rep["total"] / goal
                total_card.sub_l.setText(f"{min(ratio, 9.99) * 100:.0f}% de tu meta de {fmt_dur(goal)}")
                total_card.add(Meter(ratio, p.success if ratio >= 1 else p.accent, 8))
            else:
                total_card.sub_l.setText("Tiempo realmente estudiado")
            grid.add(total_card)
            grid.add(StatCard("Inicio → fin", f"{fmt_clock(rep['first'], fmt)} → {fmt_clock(rep['last'], fmt)}",
                              f"Intervalo total: {fmt_dur(rep['span'])}"))
            grid.add(StatCard("Concentración", f"{rep['efficiency'] * 100:.0f}%",
                              f"Estudio real dentro de tus sesiones · pausas y descansos: {fmt_dur(rep['gaps'])}"))
            grid.add(self._lost_card(rep))
            self.focus_card(grid, day, day)
            lr = rep["longest_range"]
            grid.add(StatCard("Bloque continuo más largo", fmt_dur(rep["longest"]),
                              f"{fmt_clock(lr[0], fmt)} – {fmt_clock(lr[1], fmt)}"))
            grid.add(StatCard("Sesiones", str(rep["sessions"]),
                              f"{len(rep['blocks'])} {'bloque' if len(rep['blocks']) == 1 else 'bloques'} de estudio"))
        yield
        self.insights_card(insight_lines)
        yield
        self.apps_card(day, day)
        yield
        self.patterns_card()
        yield
        if rep["slices"] and s["show_timeline"]:
            self.card("Línea de tiempo", "cada bloque es tiempo de estudio real").add(
                TimelineChart(rep["slices"], app.subject_color_map(), fmt))
        yield
        if rep["slices"]:
            self.hour_chart(rep["slices"])
            yield
            if s["show_subjects"]:
                self.breakdown(self.card("Por materia"), rep["by_subject"])
                yield
        self._compare_day(stats, day, rep)
        yield
        if s["habits_enabled"]:
            self.habits_card(day_rows=habits_for_day(app.store.data, day, today))
            yield
        yield from self.sessions_card(day, day, show_date=False)

    def _compare_day(self, stats, day, rep):
        p = pal()
        yday = stats.total(day - dt.timedelta(days=1))
        last_week = stats.total(day - dt.timedelta(days=7))
        recent = [x for x in (stats.total(day - dt.timedelta(days=i)) for i in range(1, 8)) if x >= 60]
        avg = sum(recent) / len(recent) if recent else 0
        rows = [("Ayer" if day == self.app.today() else "Día anterior", yday),
                (f"Mismo día la semana pasada ({DIAS[day.weekday()]})", last_week),
                ("Promedio de tus últimos 7 días de estudio", avg)]
        c = self.card("Comparación")
        top = max([rep["total"]] + [r[1] for r in rows]) or 1
        for label, v in [("Este día", rep["total"])] + rows:
            txt = fmt_dur(v)
            if label != "Este día" and v >= 60 and rep["total"] > 0:
                txt += f"   {fmt_delta(pct_delta(rep['total'], v))}"
            self.bar_row(c, label, txt, v / top, p.accent if label == "Este día" else blend(p.muted, p.card, 0.35))

    def _range(self, stats, kind, a, b, today):
        app, p = self.app, pal()
        s = app.settings
        fmt = s["time_format"]
        rep = stats.range_report(a, b, today)
        goal = int(s["daily_goal_min"]) * 60
        prev = None
        if kind in ("week", "month"):
            pa, pb = period_bounds(kind, shift_anchor(kind, self.ui["anchor"], -1), s["week_start"])
            prev = stats.range_report(pa, pb, today)
            if a <= today <= b:
                n = (today - a).days + 1
                prev = dict(prev, total=sum(prev["totals"][:n]), partial=True)
        grid = self.cards_grid()
        delta = ("", None)
        if prev and prev["total"] >= 60:
            delta = self._delta(rep["total"], prev["total"])
        grid.add(StatCard("Total estudiado", fmt_dur(rep["total"]),
                          f"{rep['sessions']} {'sesión' if rep['sessions'] == 1 else 'sesiones'}", *delta))
        elapsed = len([d for d in rep["days"] if d <= today])
        grid.add(StatCard("Promedio por día de estudio", fmt_dur(rep["avg_active"]),
                          f"{rep['active_days']} de {elapsed} días con estudio · {fmt_dur(rep['avg_all'])} por día en total"))
        if rep["best_day"]:
            d, v = rep["best_day"]
            grid.add(StatCard("Mejor día", fmt_dur(v), f"{DIAS[d.weekday()].capitalize()} {d.day} de {d.strftime('%m/%Y')}"))
        else:
            grid.add(StatCard("Mejor día", "—", "Sin datos aún"))
        grid.add(self._lost_card(rep))
        self.focus_card(grid, a, b)
        ld = rep["longest_day"]
        grid.add(StatCard("Bloque continuo más largo", fmt_dur(rep["longest"]),
                          f"El {date_short(ld)}" if ld else "Sin datos aún"))
        if rep["avg_start"] is not None and kind != "total":
            grid.add(StatCard("Horario habitual", f"{fmt_clock(rep['avg_start'], fmt)} → {fmt_clock(rep['avg_end'], fmt)}",
                              "Promedio de primer inicio y último fin"))
        if kind == "total":
            grid.add(StatCard("Racha", f"{stats.streak(today)} días", f"Mejor racha: {stats.best_streak()} días"))
        else:
            hit = sum(1 for d, v in zip(rep["days"], rep["totals"]) if goal and v >= goal and d <= today)
            grid.add(StatCard("Meta diaria cumplida", f"{hit} {'día' if hit == 1 else 'días'}" if goal else "—",
                              f"Meta: {fmt_dur(goal)}" if goal else "Sin meta definida (ver Ajustes)"))
        yield
        self.insights_card(range_insights(stats, kind, rep, prev, today, goal, None, fmt))
        yield
        self.apps_card(a, b)
        yield
        self.patterns_card()
        yield
        meta = app.subject_meta()
        if kind == "month":
            self.card("Calendario de calor").add(
                MonthHeatmap(a, dict(zip(rep["days"], rep["totals"])), s["week_start"], goal or None, today))
        c = self.card({"week": "Cada día de la semana", "month": "Cada día del mes", "total": "Últimos 12 meses"}[kind])
        items, goal_line = [], None
        if kind == "total":
            for i in range(11, -1, -1):
                m0 = add_months(today.replace(day=1), -i)
                m1 = add_months(m0, 1) - dt.timedelta(days=1)
                mr = stats.range_report(m0, m1, today)
                by = defaultdict(float)
                for sub_d in mr["per_day_subject"].values():
                    for sid, v in sub_d.items():
                        by[sid] += v
                items.append(self._bar_item(m0.strftime("%m/%y"), by, meta, f"{month_label(m0)}: {fmt_dur(mr['total'])}",
                                            bold=i == 0))
        else:
            for d in rep["days"]:
                label = f"{DIAS_CORTOS[d.weekday()]} {d.day}" if kind == "week" else str(d.day)
                tip = f"{DIAS[d.weekday()].capitalize()} {d.day}: {fmt_dur(rep['totals'][rep['days'].index(d)])}"
                items.append(self._bar_item(label, rep["per_day_subject"].get(d, {}), meta, tip,
                                            bold=d == today, dim=d > today))
            goal_line = goal or None
        c.add(BarChart(items, goal_line, height=240))
        yield
        if prev and (prev["total"] >= 60 or rep["total"] >= 60):
            label_prev = ("Semana anterior" if kind == "week" else "Mes anterior") + \
                         (" (mismos días)" if prev.get("partial") else "")
            c = self.card("Comparación con el periodo anterior")
            top = max(rep["total"], prev["total"]) or 1
            self.bar_row(c, "Este periodo", fmt_dur(rep["total"]), rep["total"] / top, p.accent)
            self.bar_row(c, label_prev, fmt_dur(prev["total"]), prev["total"] / top, blend(p.muted, p.card, 0.35))
        if kind in ("month", "total") and max(rep["by_weekday"]) > 0:
            c = self.card("Promedio por día de la semana", "tiempo medio estudiado cada día")
            c.add(BarChart([{"label": DIAS_CORTOS[i], "stack": [(p.accent, rep["by_weekday"][i], "")],
                             "tip": f"{DIAS[i].capitalize()}: {fmt_dur(rep['by_weekday'][i])} de media"}
                            for i in range(7)], height=180))
        all_slices = [sl for d in rep["days"] for sl in stats.by_day.get(d, [])]
        if all_slices:
            self.hour_chart(all_slices)
            yield
        if s["show_subjects"]:
            self.breakdown(self.card("Por materia"), rep["by_subject"])
            yield
        if s["habits_enabled"]:
            self.habits_card(rep_rows=habits_for_range(app.store.data, a, b, today))
            yield
        yield from self.sessions_card(a, b, limit=30 if kind == "total" else 50)

    def _bar_item(self, label, by_subject, meta, tip, bold=False, dim=False):
        p = pal()
        stack = []
        for sid, secs in sorted(by_subject.items(), key=lambda kv: -kv[1]):
            name, col = meta.get(sid, ("Materia", p.accent))
            stack.append((col or p.accent, secs, name))
        lines = [tip] + [f"  {n}: {fmt_dur(sec)}" for _, sec, n in stack] if len(stack) > 1 else [tip]
        return {"label": label, "stack": stack, "tip": "\n".join(lines), "bold": bold, "dim": dim}
