from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (CaptionLabel, FluentIcon, LineEdit, PrimaryPushButton, PushButton, StrongBodyLabel,
                            ToolButton, TransparentToolButton)

from ..stats import ALL
from ..theme import SUBJECT_COLORS, valid_hex
from ..util import fmt_dur
from ..widgets import Card, ColorDot, Heading, ask_text, confirm, info, muted, pick_color
from .base import BaseView


class SubjectsView(BaseView):
    def __init__(self, app):
        super().__init__(app, "subjects")
        self.v.addWidget(Heading("Materias"))
        self.new_color = SUBJECT_COLORS[len(app.store.data["subjects"]) % len(SUBJECT_COLORS)]
        self._build_add()
        self.list_w = QWidget()
        self.list = QVBoxLayout(self.list_w)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(10)
        self.v.addWidget(self.list_w)
        self.v.addStretch(1)

    def on_show(self):
        self.render()

    def _build_add(self):
        card = Card(pad=22)
        self.v.addWidget(card)
        card.add(StrongBodyLabel("Agregar materia"))
        card.add(muted("Ponle el nombre que quieras: sirve para ver cuánto tiempo dedicas a cada una "
                       "(por día, semana, mes o en total)."))
        row = QHBoxLayout()
        self.swatch = ColorDot(self.new_color, 32)
        self.swatch.clicked.connect(self._choose_new_color)
        row.addWidget(self.swatch)
        self.name_f = LineEdit()
        self.name_f.setPlaceholderText("Nombre de la materia")
        self.name_f.setClearButtonEnabled(True)
        self.name_f.returnPressed.connect(self._add)
        row.addWidget(self.name_f, 1)
        btn = PrimaryPushButton(FluentIcon.ADD, "Agregar")
        btn.clicked.connect(self._add)
        row.addWidget(btn)
        card.v.addLayout(row)

    def _choose_new_color(self):
        col = pick_color(self.app, self.new_color)
        if col and valid_hex(col):
            self.new_color = col
            self.swatch.set_color(col)

    def _add(self):
        name = self.name_f.text().strip()
        if not name:
            return
        if any(s["name"].lower() == name.lower() for s in self.app.store.data["subjects"]):
            info(self.app, "Materia repetida", f"Ya existe una materia llamada «{name}».")
            return
        self.app.store.add_subject(name, self.new_color)
        n = len(self.app.store.data["subjects"])
        self.new_color = SUBJECT_COLORS[n % len(SUBJECT_COLORS)]
        self.swatch.set_color(self.new_color)
        self.name_f.clear()
        self.render()

    def render(self):
        app = self.app
        self.clear(self.list)
        subjects = app.store.data["subjects"]
        if not subjects:
            card = Card()
            card.add(muted("Todavía no tienes materias. Agrega la primera arriba."))
            self.list.addWidget(card)
            return
        stats = app.get_stats(ALL, live=False)
        totals, counts = {}, {}
        for sl in stats.by_day.values():
            for s in sl:
                totals[s.subject_id] = totals.get(s.subject_id, 0) + s.secs
        for s in app.store.data["sessions"]:
            counts[s.get("subject_id")] = counts.get(s.get("subject_id"), 0) + 1
        for sub in subjects:
            card = Card(pad=14)
            row = QHBoxLayout()
            dot = ColorDot(sub["color"], 30)
            dot.clicked.connect(lambda s=sub: self._recolor(s))
            row.addWidget(dot)
            col = QVBoxLayout()
            col.setSpacing(0)
            col.addWidget(StrongBodyLabel(sub["name"]))
            n = counts.get(sub["id"], 0)
            col.addWidget(CaptionLabel(f"{fmt_dur(totals.get(sub['id'], 0))} en total  ·  "
                                       f"{n} {'sesión' if n == 1 else 'sesiones'}"))
            row.addLayout(col, 1)
            ren = TransparentToolButton(FluentIcon.EDIT)
            ren.setToolTip("Renombrar")
            ren.clicked.connect(lambda _=False, s=sub: self._rename(s))
            rem = TransparentToolButton(FluentIcon.DELETE)
            rem.setToolTip("Quitar")
            rem.clicked.connect(lambda _=False, s=sub: self._remove(s))
            row.addWidget(ren)
            row.addWidget(rem)
            card.v.addLayout(row)
            self.list.addWidget(card)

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
