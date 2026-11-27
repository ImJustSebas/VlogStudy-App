import datetime as dt
import tkinter as tk
from collections import defaultdict

from ..charts import BarChart, MonthHeatmap, TimelineChart
from ..stats import (ALL, add_hours, day_insights, habits_for_day, habits_for_range, period_bounds,
                     range_insights, shift_anchor)
from ..theme import blend, px
from ..timeengine import manual_record
from ..util import (DIAS, DIAS_CORTOS, add_months, date_long, date_short, fmt_clock, fmt_delta, fmt_dur,
                    fmt_hour_label, month_label, pct_delta)
from ..widgets import (Btn, Card, Field, FlowGrid, Lbl, ProgressBar, Segmented, Select, Spin, StatCard,
                       WrapLabel, WrapRow, confirm, Dialog, info, pick_date)
from .base import BaseView
from .study import MODE_NAMES

KINDS = [("day", "Día"), ("week", "Semana"), ("month", "Mes"), ("total", "Total")]


class SplitBar(tk.Canvas):

    def __init__(self, master, t, parts, height=12):
        super().__init__(master, height=px(height), bg=master.cget("bg"), highlightthickness=0, bd=0)
        self.t, self.parts = t, parts
        self.bind("<Configure>", lambda e: self._draw())

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        total = sum(v for _, v in self.parts) or 1
        x = 0.0
        for color, v in self.parts:
            nx = x + w * v / total
            self.create_rectangle(x, 0, nx, h, fill=color, outline=self.t.surface, width=1)
            x = nx


class StatsView(BaseView):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        t = self.t
        st = app.__dict__.setdefault("stats_ui", {"kind": "day", "anchor": app.today(), "flt": ALL})
        self.ui = st
        top = tk.Frame(self, bg=t.bg)
        top.pack(fill="x", padx=px(22), pady=(px(18), px(8)))
        Lbl(top, t, "Estadísticas", 21, "bold", anchor="w").pack(fill="x")
        ctl = WrapRow(top, gap=10)
        ctl.pack(fill="x", pady=(px(12), 0))
        ctl.add(Segmented(ctl, t, KINDS, self.ui["kind"], self._on_kind))
        self.subject_sel = ctl.add(Select(ctl, t, self._subject_options(), self.ui["flt"], self._on_subject, width=16))
        nav_row = WrapRow(top, gap=0)
        nav_row.pack(fill="x", pady=(px(2), 0))
        self.nav = tk.Frame(nav_row, bg=t.bg)
        nav_row.add(self.nav)
        self.prev_btn = Btn(self.nav, t, "◀", lambda: self._shift(-1), "ghost", padx=12, pady=6)
        self.prev_btn.pack(side="left")
        self.label_btn = Btn(self.nav, t, "", self._pick, "soft", pady=6)
        self.label_btn.pack(side="left", padx=px(6))
        self.next_btn = Btn(self.nav, t, "▶", lambda: self._shift(1), "ghost", padx=12, pady=6)
        self.next_btn.pack(side="left")
        self.today_btn = Btn(self.nav, t, "Hoy", self._today, "ghost", pady=6)
        self.today_btn.pack(side="left", padx=px(6))
        self.updated_l = Lbl(top, t, "", 9, color=t.muted, anchor="w")
        self.updated_l.pack(fill="x", pady=(px(4), 0))
        self.page = self.make_page(top=6)
        self.body = tk.Frame(self.page, bg=t.bg)
        self.body.pack(fill="x")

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

    def _on_kind(self, k):
        self.ui["kind"] = k
        self.refresh()

    def _on_subject(self, v):
        self.ui["flt"] = v
        self.refresh()

    def _shift(self, n):
        self.ui["anchor"] = shift_anchor(self.ui["kind"], self.ui["anchor"], n)
        self.refresh()

    def _today(self):
        self.ui["anchor"] = self.app.today()
        self.refresh()

    def _pick(self):
        if self.ui["kind"] == "total":
            return
        stats = self.app.get_stats(self.ui["flt"], live=False)
        marks = {d for d in stats.by_day if stats.total(d) >= 60}
        d = pick_date(self.app, self.ui["anchor"], marks, self.app.settings["week_start"])
        if d:
            self.ui["anchor"] = d
            self.refresh()

    def on_show(self):
        self.subject_sel.set_options(self._subject_options(), self.ui["flt"])
        self.ui["flt"] = self.subject_sel.get()
        if self.ui["anchor"] > self.app.today() and self.ui["kind"] != "total":
            self.ui["anchor"] = self.app.today()
        self.refresh()

    def refresh(self, keep_scroll=False):
        app, t = self.app, self.t
        y = self.scroll.yview() if keep_scroll else 0.0
        for w in self.body.winfo_children():
            w.destroy()
        today = app.today()
        stats = app.get_stats(self.ui["flt"])
        kind, anchor = self.ui["kind"], self.ui["anchor"]
        ws = app.settings["week_start"]
        a, b = period_bounds(kind, anchor, ws, stats.first_day or today)
        self._set_label(kind, a, b, today)
        self.updated_l.configure(text=f"Actualizado a las {dt.datetime.now().strftime('%H:%M:%S')}")
        try:
            if kind == "day":
                self._day(stats, anchor, today)
            else:
                self._range(stats, kind, a, b, today)
        except Exception:
            import sys
            app._report_exception(*sys.exc_info())
            Lbl(self.body, t, "No se pudieron calcular las estadísticas de este periodo.", 11,
                color=t.danger).pack(pady=px(20))
        self.update_idletasks()
        self.scroll.yset(y)

    def _set_label(self, kind, a, b, today):
        self._label_args = (kind, a, b, today)
        short = self.app.compact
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
        self.label_btn.configure(text=txt)
        total = kind == "total"
        for btn in (self.prev_btn, self.next_btn, self.today_btn):
            btn.set_disabled(total)
        self.label_btn.set_disabled(total)
        if not total:
            self.next_btn.set_disabled(b >= today)

    def on_resize(self):
        if getattr(self, "_label_args", None):
            self._set_label(*self._label_args)

    def card(self, title, sub=None, pad=22):
        c = Card(self.body, self.t, pad=pad)
        c.pack(fill="x", pady=(0, px(16)))
        if title:
            c.title(title, sub)
        return c.inner

    def cards_grid(self, min_col=200):
        g = FlowGrid(self.body, min_col=min_col, gap=16)
        g.pack(fill="x", pady=(0, px(16)))
        return g

    def insights_card(self, lines):
        if not self.app.settings["show_insights"] or not lines:
            return
        t = self.t
        c = self.card("Lo que dicen tus datos")
        for line in lines:
            row = tk.Frame(c, bg=t.surface)
            row.pack(fill="x", pady=px(3))
            tk.Label(row, text="●", fg=t.accent, bg=t.surface, font=t.font(7)).pack(side="left", anchor="n",
                                                                                      pady=(px(5), 0))
            WrapLabel(row, t, line, 10).pack(side="left", fill="x", expand=True, padx=(px(8), 0))

    def breakdown(self, parent, by_subject):
        t, app = self.t, self.app
        meta = app.subject_meta()
        total = sum(by_subject.values())
        if total <= 0:
            Lbl(parent, t, "Sin datos de estudio en este periodo", 10, color=t.muted).pack(pady=px(10))
            return
        items = sorted(by_subject.items(), key=lambda kv: -kv[1])
        colors = [(meta.get(sid, ("", t.muted))[1] or t.muted, v) for sid, v in items]
        SplitBar(parent, t, colors, 12).pack(fill="x", pady=(0, px(10)))
        for sid, secs in items:
            name, color = meta.get(sid, ("Materia borrada", t.muted))
            row = tk.Frame(parent, bg=t.surface)
            row.pack(fill="x", pady=px(3))
            tk.Label(row, text="●", fg=color or t.muted, bg=t.surface, font=t.font(10)).pack(side="left")
            Lbl(row, t, f" {name}", 10, anchor="w").pack(side="left")
            Lbl(row, t, f"{fmt_dur(secs)}  ·  {secs / total * 100:.0f}%", 10, "bold", color=t.text).pack(side="right")
            bar = ProgressBar(parent, t, secs / items[0][1], color or t.accent, height=6, bg=t.surface)
            bar.pack(fill="x", pady=(0, px(4)))

    def habits_card(self, rep_rows=None, day_rows=None, today=None):
        app, t = self.app, self.t
        if not app.settings["habits_enabled"]:
            return
        c = self.card("Hábitos")
        data = app.store.data
        if day_rows is not None:
            if not day_rows:
                Lbl(c, t, "No tenías hábitos activos este día. Agrégalos en la sección Hábitos.", 10,
                    color=t.muted, anchor="w").pack(fill="x")
            for h, state in day_rows:
                row = tk.Frame(c, bg=t.surface)
                row.pack(fill="x", pady=px(3))
                sym, col, txt = {"done": ("✔", t.success, "Hecho"), "missed": ("✘", t.danger, "Te faltó este hábito"),
                                 "pending": ("○", t.warn, "Pendiente hoy"),
                                 "future": ("○", t.muted, "")}[state]
                Lbl(row, t, sym, 12, "bold", color=col, width=2).pack(side="left")
                Lbl(row, t, h["name"], 10).pack(side="left")
                Lbl(row, t, txt, 9, color=col).pack(side="right")
            return
        if not rep_rows:
            Lbl(c, t, "Sin hábitos registrados en este periodo.", 10, color=t.muted, anchor="w").pack(fill="x")
            return
        for r in rep_rows:
            due = max(r["due"], 1)
            rate = r["done"] / due
            row = tk.Frame(c, bg=t.surface)
            row.pack(fill="x", pady=(px(4), 0))
            Lbl(row, t, r["habit"]["name"], 10, anchor="w").pack(side="left")
            Lbl(row, t, f"{r['done']}/{r['due']} días · {rate * 100:.0f}%", 10, "bold").pack(side="right")
            ProgressBar(c, t, rate, t.success if rate >= 0.8 else (t.warn if rate >= 0.5 else t.danger),
                        height=6, bg=t.surface).pack(fill="x", pady=(px(3), px(2)))
            if r["missed"]:
                shown = [f"{DIAS_CORTOS[d.weekday()]} {d.day}" for d in r["missed"][:8]]
                more = f" (+{len(r['missed']) - 8})" if len(r["missed"]) > 8 else ""
                WrapLabel(c, t, "Faltó: " + ", ".join(shown) + more, 9, color=t.danger).pack(fill="x")

    def hour_chart(self, slices):
        t, app = self.t, self.app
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
                    name, col = meta.get(sid, ("Materia", t.accent))
                    stack.append((col or t.accent, arr[h], name))
                    tot += arr[h]
            items.append({"label": fmt_hour_label(h, fmt), "stack": stack,
                          "tip": f"{fmt_clock(h * 60, fmt)} – {fmt_clock(((h + 1) % 24) * 60, fmt)}: {fmt_dur(tot)}"})
        BarChart(c, t, items, height=170).pack(fill="x")

    def sessions_card(self, a, b, limit=40, show_date=True):
        app, t = self.app, self.t
        if not app.settings["show_sessions"]:
            return
        meta = app.subject_meta()
        flt = self.ui["flt"]
        rows = []
        for s in app.store.data["sessions"]:
            d = dt.datetime.fromisoformat(s["start"]).date()
            if a <= d <= b and (flt == ALL or s.get("subject_id") == flt):
                rows.append(s)
        rows.sort(key=lambda s: s["start"], reverse=True)
        c = self.card("Sesiones", f"{len(rows)} en total" if rows else None)
        fmt = app.settings["time_format"]
        if not rows:
            Lbl(c, t, "Aún no hay sesiones en este periodo.", 10, color=t.muted, anchor="w").pack(fill="x")
        for s in rows[:limit]:
            st, en = dt.datetime.fromisoformat(s["start"]), dt.datetime.fromisoformat(s["end"])
            name, color = meta.get(s.get("subject_id"), (s.get("subject_name") or "Sin materia", t.muted))
            rowc = Card(c, t, pad=10, radius=12, fill=t.surface2, outline=False)
            rowc.pack(fill="x", pady=px(4))
            row = rowc.inner
            tk.Label(row, text="●", fg=color or t.muted, bg=t.surface2, font=t.font(11)).pack(side="left")
            info_f = tk.Frame(row, bg=t.surface2)
            info_f.pack(side="left", fill="x", expand=True, padx=px(8))
            when = f"{date_short(st.date())} · " if show_date else ""
            Lbl(info_f, t, f"{name}", 10, "bold", anchor="w", bg=t.surface2).pack(fill="x")
            Lbl(info_f, t, f"{when}{fmt_clock(st, fmt)} – {fmt_clock(en, fmt)}  ·  "
                           f"{MODE_NAMES.get(s.get('mode'), '')}", 9, color=t.muted, anchor="w",
                bg=t.surface2).pack(fill="x")
            Btn(row, t, "✕", lambda sid=s["id"]: self._delete(sid), "plain", padx=10, pady=4).pack(side="right")
            Lbl(row, t, fmt_dur(s["seconds"]), 10, "bold", bg=t.surface2).pack(side="right", padx=px(6))
        if len(rows) > limit:
            Lbl(c, t, f"Mostrando las {limit} más recientes.", 9, color=t.muted).pack(pady=(px(6), 0))
        Btn(c, t, "+ Agregar sesión manual", lambda: self._manual(a if a == b else min(b, self.app.today())),
            "soft", pady=7).pack(anchor="w", pady=(px(10), 0))

    def _delete(self, sid):
        if confirm(self.app, "Borrar sesión", "Esta sesión se eliminará de tus estadísticas.", "Borrar", danger=True):
            self.app.store.delete_session(sid)
            self.app.update_side_info()
            self.refresh(keep_scroll=True)

    def _manual(self, day):
        app, t = self.app, self.t
        d = Dialog(app, "Agregar sesión manual")
        Lbl(d.content, t, "Agregar sesión manual", 13, "bold", anchor="w").pack(fill="x")
        Lbl(d.content, t, "Para registrar estudio que olvidaste anotar.", 9, color=t.muted, anchor="w").pack(fill="x")
        state = {"day": min(day, app.today())}
        form = tk.Frame(d.content, bg=t.surface)
        form.pack(fill="x", pady=(px(12), 0))
        Lbl(form, t, "Fecha", 9, color=t.muted, anchor="w").grid(row=0, column=0, sticky="w")
        date_btn = Btn(form, t, "", None, "ghost", pady=6)
        date_btn.grid(row=1, column=0, sticky="w", padx=(0, px(10)), pady=(px(3), px(10)))

        def set_day(x):
            state["day"] = x
            date_btn.configure(text=date_long(x))

        def choose():
            x = pick_date(app, state["day"], set(), app.settings["week_start"])
            if x:
                set_day(min(x, app.today()))

        date_btn.command = choose
        set_day(state["day"])
        Lbl(form, t, "Hora de inicio (HH:MM)", 9, color=t.muted, anchor="w").grid(row=2, column=0, sticky="w")
        start_f = Field(form, t, "18:00", width=8, justify="center")
        start_f.grid(row=3, column=0, sticky="w", pady=(px(3), px(10)))
        Lbl(form, t, "Duración (min)", 9, color=t.muted, anchor="w").grid(row=2, column=1, sticky="w")
        dur = Spin(form, t, 30, 1, 720, 5)
        dur.grid(row=3, column=1, sticky="w", pady=(px(3), px(10)))
        Lbl(form, t, "Materia", 9, color=t.muted, anchor="w").grid(row=4, column=0, sticky="w")
        opts = [(None, "Sin materia")] + [(s["id"], s["name"]) for s in app.store.data["subjects"]]
        sel = Select(form, t, opts, app.settings.get("last_subject"), width=20)
        sel.grid(row=5, column=0, columnspan=2, sticky="w", pady=(px(3), 0))
        err = Lbl(d.content, t, "", 9, color=t.danger, anchor="w")
        err.pack(fill="x", pady=(px(8), 0))

        def save():
            dur.commit()
            try:
                hh, mm = start_f.get().replace(".", ":").split(":")
                start = dt.datetime.combine(state["day"], dt.time(int(hh), int(mm)))
            except ValueError:
                err.configure(text="La hora debe tener formato HH:MM (por ejemplo 18:30).")
                return
            if start > dt.datetime.now():
                err.configure(text="La sesión no puede empezar en el futuro.")
                return
            app.store.add_session(manual_record(app.store.subject(sel.get()), start, dur.get()))
            d.close(True)

        brow = tk.Frame(d.content, bg=t.surface)
        brow.pack(fill="x", pady=(px(14), 0))
        Btn(brow, t, "Guardar", save, "primary").pack(side="right")
        Btn(brow, t, "Cancelar", lambda: d.close(False), "ghost").pack(side="right", padx=px(8))
        if d.show():
            app.update_side_info()
            self.refresh(keep_scroll=True)

    def _day(self, stats, day, today):
        app, t = self.app, self.t
        s = app.settings
        fmt = s["time_format"]
        rep = stats.day_report(day)
        goal = int(s["daily_goal_min"]) * 60
        prev = stats.total(day - dt.timedelta(days=1))
        insight_lines = day_insights(stats, day, today, goal, fmt)
        if not rep["first"]:
            c = self.card(None, pad=20)
            row = tk.Frame(c, bg=t.surface)
            row.pack(fill="x")
            Lbl(row, t, "Estudio real", 9, color=t.muted).pack(side="left", anchor="s")
            Lbl(row, t, "0 min", 18, "bold").pack(side="right")
            msg = insight_lines[0] if insight_lines else "Sin estudio registrado."
            WrapLabel(c, t, msg, 10, color=t.muted).pack(fill="x", pady=(px(6), 0))
            if goal:
                ProgressBar(c, t, 0, t.accent, height=8, bg=t.surface).pack(fill="x", pady=(px(10), 0))
            insight_lines = []
        else:
            grid = self.cards_grid()
            total_card = StatCard(grid, t, "Estudio real", fmt_dur(rep["total"]),
                                  "", *self._delta(rep["total"], prev, "vs. ayer"))
            if goal:
                ratio = rep["total"] / goal
                total_card.sub_l.configure(text=f"{min(ratio, 9.99) * 100:.0f}% de tu meta de {fmt_dur(goal)}")
                ProgressBar(total_card.inner, t, ratio, t.success if ratio >= 1 else t.accent, height=8,
                            bg=t.surface).pack(fill="x", pady=(px(8), 0))
            else:
                total_card.sub_l.configure(text="Tiempo realmente estudiado")
            grid.add(total_card)
            grid.add(StatCard(grid, t, "Inicio → fin",
                              f"{fmt_clock(rep['first'], fmt)} → {fmt_clock(rep['last'], fmt)}",
                              f"Intervalo total: {fmt_dur(rep['span'])}"))
            eff = rep["efficiency"] * 100
            grid.add(StatCard(grid, t, "Concentración", f"{eff:.0f}%",
                              f"Estudio real dentro del intervalo · pausas y descansos: {fmt_dur(rep['gaps'])}"))
            lr = rep["longest_range"]
            grid.add(StatCard(grid, t, "Bloque continuo más largo", fmt_dur(rep["longest"]),
                              f"{fmt_clock(lr[0], fmt)} – {fmt_clock(lr[1], fmt)}"))
            grid.add(StatCard(grid, t, "Sesiones", str(rep["sessions"]),
                              f"{len(rep['blocks'])} {'bloque' if len(rep['blocks']) == 1 else 'bloques'} de estudio"))
        self.insights_card(insight_lines)
        if rep["slices"] and s["show_timeline"]:
            c = self.card("Línea de tiempo", "cada bloque es tiempo de estudio real")
            TimelineChart(c, t, rep["slices"], app.subject_color_map(), fmt).pack(fill="x")
        if rep["slices"]:
            self.hour_chart(rep["slices"])
            if s["show_subjects"]:
                self.breakdown(self.card("Por materia"), rep["by_subject"])
        self._compare_day(stats, day, rep)
        if s["habits_enabled"]:
            self.habits_card(day_rows=habits_for_day(app.store.data, day, today))
        self.sessions_card(day, day, show_date=False)

    def _delta(self, cur, prev, label):
        if prev < 60:
            return "", None
        pct = pct_delta(cur, prev)
        if pct is None:
            return "", None
        return fmt_delta(pct), (pct >= 0)

    def _compare_day(self, stats, day, rep):
        t = self.t
        yday = stats.total(day - dt.timedelta(days=1))
        last_week = stats.total(day - dt.timedelta(days=7))
        recent = [stats.total(day - dt.timedelta(days=i)) for i in range(1, 8)]
        recent = [x for x in recent if x >= 60]
        avg = sum(recent) / len(recent) if recent else 0
        rows = [("Ayer" if day == self.app.today() else "Día anterior", yday),
                (f"Mismo día la semana pasada ({DIAS[day.weekday()]})", last_week),
                ("Promedio de tus últimos 7 días de estudio", avg)]
        c = self.card("Comparación")
        top = max([rep["total"]] + [r[1] for r in rows]) or 1
        for label, v in [("Este día", rep["total"])] + rows:
            row = tk.Frame(c, bg=t.surface)
            row.pack(fill="x", pady=(px(4), 0))
            Lbl(row, t, label, 10, anchor="w").pack(side="left")
            txt = fmt_dur(v)
            if label != "Este día" and v >= 60 and rep["total"] > 0:
                txt += f"   {fmt_delta(pct_delta(rep['total'], v))}"
            Lbl(row, t, txt, 10, "bold").pack(side="right")
            ProgressBar(c, t, v / top, t.accent if label == "Este día" else blend(t.muted, t.surface, 0.35),
                        height=9, bg=t.surface).pack(fill="x", pady=(px(4), px(6)))

    def _range(self, stats, kind, a, b, today):
        app, t = self.app, self.t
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
        sub = f"{rep['sessions']} {'sesión' if rep['sessions'] == 1 else 'sesiones'}"
        if prev and prev["total"] >= 60:
            delta = self._delta(rep["total"], prev["total"], "")
        grid.add(StatCard(grid, t, "Total estudiado", fmt_dur(rep["total"]), sub, *delta))
        elapsed = len([d for d in rep["days"] if d <= today])
        grid.add(StatCard(grid, t, "Promedio por día de estudio", fmt_dur(rep["avg_active"]),
                          f"{rep['active_days']} de {elapsed} días con estudio · {fmt_dur(rep['avg_all'])} por día en total"))
        if rep["best_day"]:
            d, v = rep["best_day"]
            grid.add(StatCard(grid, t, "Mejor día", fmt_dur(v), f"{DIAS[d.weekday()].capitalize()} {d.day} de {d.strftime('%m/%Y')}"))
        else:
            grid.add(StatCard(grid, t, "Mejor día", "—", "Sin datos aún"))
        ld = rep["longest_day"]
        grid.add(StatCard(grid, t, "Bloque continuo más largo", fmt_dur(rep["longest"]),
                          f"El {date_short(ld)}" if ld else "Sin datos aún"))
        if rep["avg_start"] is not None and kind != "total":
            grid.add(StatCard(grid, t, "Horario habitual",
                              f"{fmt_clock(rep['avg_start'], fmt)} → {fmt_clock(rep['avg_end'], fmt)}",
                              "Promedio de primer inicio y último fin"))
        if kind == "total":
            grid.add(StatCard(grid, t, "Racha", f"{stats.streak(today)} días", f"Mejor racha: {stats.best_streak()} días"))
        else:
            hit = sum(1 for d, v in zip(rep["days"], rep["totals"]) if goal and v >= goal and d <= today)
            grid.add(StatCard(grid, t, "Meta diaria cumplida", f"{hit} {'día' if hit == 1 else 'días'}" if goal else "—",
                              f"Meta: {fmt_dur(goal)}" if goal else "Sin meta definida (ver Ajustes)"))
        self.insights_card(range_insights(stats, kind, rep, prev, today, goal, None, fmt))
        meta = app.subject_meta()
        if kind == "month":
            c = self.card("Calendario de calor")
            MonthHeatmap(c, t, a, dict(zip(rep["days"], rep["totals"])), s["week_start"],
                         goal or None, today).pack(fill="x")
        c = self.card({"week": "Cada día de la semana", "month": "Cada día del mes",
                       "total": "Últimos 12 meses"}[kind])
        items = []
        if kind == "total":
            for i in range(11, -1, -1):
                m0 = add_months(today.replace(day=1), -i)
                m1 = add_months(m0, 1) - dt.timedelta(days=1)
                mr = stats.range_report(m0, m1, today)
                by = defaultdict(float)
                for sub_d in mr["per_day_subject"].values():
                    for sid, v in sub_d.items():
                        by[sid] += v
                items.append(self._bar_item(f"{m0.strftime('%m/%y')}", by, meta, f"{month_label(m0)}: {fmt_dur(mr['total'])}",
                                            bold=i == 0))
            goal_line = None
        else:
            for d in rep["days"]:
                label = f"{DIAS_CORTOS[d.weekday()]} {d.day}" if kind == "week" else str(d.day)
                tip = f"{DIAS[d.weekday()].capitalize()} {d.day}: {fmt_dur(rep['totals'][rep['days'].index(d)])}"
                items.append(self._bar_item(label, rep["per_day_subject"].get(d, {}), meta, tip,
                                            bold=d == today, dim=d > today))
            goal_line = goal or None
        BarChart(c, t, items, goal_line, height=230).pack(fill="x")
        if prev and (prev["total"] >= 60 or rep["total"] >= 60):
            label_prev = ("Semana anterior" if kind == "week" else "Mes anterior") +                 (" (mismos días)" if prev.get("partial") else "")
            c = self.card("Comparación con el periodo anterior")
            top = max(rep["total"], prev["total"]) or 1
            for lab, v, col in (("Este periodo", rep["total"], t.accent), (label_prev, prev["total"], t.muted)):
                row = tk.Frame(c, bg=t.surface)
                row.pack(fill="x", pady=(px(4), 0))
                Lbl(row, t, lab, 10).pack(side="left")
                Lbl(row, t, fmt_dur(v), 10, "bold").pack(side="right")
                ProgressBar(c, t, v / top, col if col == t.accent else blend(t.muted, t.surface, 0.35), height=9,
                            bg=t.surface).pack(fill="x", pady=(px(4), px(6)))
        if kind in ("month", "total") and max(rep["by_weekday"]) > 0:
            c = self.card("Promedio por día de la semana", "tiempo medio estudiado cada día")
            wd_items = [{"label": DIAS_CORTOS[i], "stack": [(t.accent, rep["by_weekday"][i], "")],
                         "tip": f"{DIAS[i].capitalize()}: {fmt_dur(rep['by_weekday'][i])} de media"} for i in range(7)]
            BarChart(c, t, wd_items, height=170).pack(fill="x")
        all_slices = [sl for d in rep["days"] for sl in stats.by_day.get(d, [])]
        if all_slices:
            self.hour_chart(all_slices)
        if s["show_subjects"]:
            self.breakdown(self.card("Por materia"), rep["by_subject"])
        if s["habits_enabled"]:
            self.habits_card(rep_rows=habits_for_range(app.store.data, a, b, today))
        self.sessions_card(a, b, limit=30 if kind == "total" else 50)

    def _bar_item(self, label, by_subject, meta, tip, bold=False, dim=False):
        t = self.t
        stack = []
        for sid, secs in sorted(by_subject.items(), key=lambda kv: -kv[1]):
            name, col = meta.get(sid, ("Materia", t.accent))
            stack.append((col or t.accent, secs, name))
        lines = [tip] + [f"  {n}: {fmt_dur(sec)}" for _, sec, n in stack] if len(stack) > 1 else [tip]
        return {"label": label, "stack": stack, "tip": "\n".join(lines), "bold": bold, "dim": dim}
