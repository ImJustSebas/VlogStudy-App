import tkinter as tk
from tkinter import colorchooser

from ..stats import ALL
from ..theme import SUBJECT_COLORS, px, valid_hex
from ..util import fmt_dur
from ..widgets import Btn, Card, Dialog, Dot, Field, Lbl, WrapLabel, ask_text, confirm
from .base import BaseView


def pick_color(app, current):
    t = app.theme
    d = Dialog(app, "Color de la materia")
    Lbl(d.content, t, "Elige un color", 13, "bold", anchor="w").pack(fill="x")
    grid = tk.Frame(d.content, bg=t.surface)
    grid.pack(pady=(px(12), 0))
    for i, col in enumerate(SUBJECT_COLORS):
        Dot(grid, t, col, 30, selected=col == current, command=lambda c=col: d.close(c)).grid(
            row=i // 5, column=i % 5, padx=px(5), pady=px(5))

    def custom():
        rgb, hexcol = colorchooser.askcolor(color=current, parent=d, title="Color personalizado")
        if hexcol:
            d.close(hexcol)

    row = tk.Frame(d.content, bg=t.surface)
    row.pack(fill="x", pady=(px(14), 0))
    Btn(row, t, "Otro color…", custom, "soft", pady=6).pack(side="left")
    Btn(row, t, "Cancelar", lambda: d.close(None), "ghost", pady=6).pack(side="right")
    return d.show()


class SubjectsView(BaseView):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.page = self.make_page()
        self.heading(self.page, "Materias")
        self.new_color = SUBJECT_COLORS[len(app.store.data["subjects"]) % len(SUBJECT_COLORS)]
        self._build_add()
        self.list_frame = tk.Frame(self.page, bg=self.t.bg)
        self.list_frame.pack(fill="x", pady=(px(18), 0))

    def on_show(self):
        self.render()

    def _build_add(self):
        t = self.t
        card = Card(self.page, t, pad=24)
        card.pack(fill="x")
        c = card.inner
        Lbl(c, t, "Agregar materia", 12, "bold", anchor="w").pack(fill="x")
        WrapLabel(c, t, "Ponle el nombre que quieras: sirve para ver cuánto tiempo dedicas a cada una "
                        "(por día, semana, mes o en total).", 9, color=t.muted).pack(fill="x", pady=(px(2), px(10)))
        row = tk.Frame(c, bg=t.surface)
        row.pack(fill="x")
        self.swatch = Dot(row, t, self.new_color, 34, command=self._choose_new_color)
        self.swatch.pack(side="left", padx=(0, px(12)))
        self.name_f = Field(row, t, "", width=20, on_enter=self._add)
        self.name_f.pack(side="left", fill="x", expand=True)
        Btn(row, t, "Agregar", self._add, "primary", pady=7).pack(side="left", padx=(px(8), 0))

    def _choose_new_color(self):
        col = pick_color(self.app, self.new_color)
        if col and valid_hex(col):
            self.new_color = col
            self.swatch.set_color(col)

    def _add(self):
        name = self.name_f.get()
        if not name:
            return
        if any(s["name"].lower() == name.lower() for s in self.app.store.data["subjects"]):
            from ..widgets import info
            info(self.app, "Materia repetida", f"Ya existe una materia llamada «{name}».")
            return
        self.app.store.add_subject(name, self.new_color)
        n = len(self.app.store.data["subjects"])
        self.new_color = SUBJECT_COLORS[n % len(SUBJECT_COLORS)]
        self.swatch.set_color(self.new_color)
        self.name_f.set("")
        self.render()

    def render(self):
        t, app = self.t, self.app
        for w in self.list_frame.winfo_children():
            w.destroy()
        subjects = app.store.data["subjects"]
        if not subjects:
            card = Card(self.list_frame, t)
            card.pack(fill="x")
            Lbl(card.inner, t, "Todavía no tienes materias. Agrega la primera arriba.", 10, color=t.muted).pack()
            return
        stats = app.get_stats(ALL, live=False)
        totals, counts = {}, {}
        for d, sl in stats.by_day.items():
            for s in sl:
                totals[s.subject_id] = totals.get(s.subject_id, 0) + s.secs
        for s in app.store.data["sessions"]:
            counts[s.get("subject_id")] = counts.get(s.get("subject_id"), 0) + 1
        for sub in subjects:
            card = Card(self.list_frame, t, pad=16, radius=14)
            card.pack(fill="x", pady=(0, px(10)))
            row = tk.Frame(card.inner, bg=t.surface)
            row.pack(fill="x")
            Dot(row, t, sub["color"], 30, command=lambda s=sub: self._recolor(s)).pack(side="left", padx=(0, px(14)))
            info_f = tk.Frame(row, bg=t.surface)
            info_f.pack(side="left", fill="x", expand=True)
            Lbl(info_f, t, sub["name"], 11, "bold", anchor="w").pack(fill="x")
            n = counts.get(sub["id"], 0)
            Lbl(info_f, t, f"{fmt_dur(totals.get(sub['id'], 0))} en total  ·  {n} {'sesión' if n == 1 else 'sesiones'}",
                9, color=t.muted, anchor="w").pack(fill="x")
            Btn(row, t, "✕", lambda s=sub: self._remove(s), "plain", padx=10, pady=6).pack(side="right")
            Btn(row, t, "Renombrar", lambda s=sub: self._rename(s), "ghost", pady=6, weight="normal").pack(side="right",
                                                                                                        padx=px(6))

    def _rename(self, sub):
        name = ask_text(self.app, "Renombrar materia", "Nuevo nombre", sub["name"])
        if name:
            self.app.store.update_subject(sub["id"], name=name)
            self.render()

    def _recolor(self, sub):
        col = pick_color(self.app, sub["color"])
        if col and valid_hex(col):
            self.app.store.update_subject(sub["id"], color=col)
            self.render()

    def _remove(self, sub):
        if confirm(self.app, "Quitar materia",
                   f"«{sub['name']}» se quitará de la lista. Sus sesiones pasadas se conservan en las "
                   "estadísticas con su nombre original.", "Quitar", danger=True):
            self.app.store.remove_subject(sub["id"])
            if self.app.settings.get("last_subject") == sub["id"]:
                self.app.settings["last_subject"] = None
            self.render()
