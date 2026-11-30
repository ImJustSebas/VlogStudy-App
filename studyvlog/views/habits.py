import datetime as dt

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (CaptionLabel, CheckBox, FluentIcon, LineEdit, PrimaryPushButton, PushButton,
                            StrongBodyLabel, TransparentToolButton)

from ..stats import habit_active
from ..theme import blend, pal
from ..util import date_long
from ..widgets import Card, Heading, colored, confirm, muted
from .base import BaseView

DAY = dt.timedelta(days=1)


class WeekDots(QWidget):

    def __init__(self, states):
        super().__init__()
        self.states = states
        self.setFixedSize(7 * 18, 18)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = pal()
        for i, st in enumerate(self.states):
            col, out = {"done": (c.success, c.success), "missed": (blend(c.card, c.danger, 0.35), c.danger),
                        "none": (c.card, c.border)}[st]
            p.setBrush(QColor(col))
            p.setPen(QPen(QColor(out), 1))
            p.drawEllipse(QRectF(i * 18 + 2, 3, 12, 12))


class HabitsView(BaseView):
    def __init__(self, app):
        super().__init__(app, "habits")
        self.day = app.today()
        self.v.addWidget(Heading("Hábitos"))
        nav = QHBoxLayout()
        self.prev_btn = TransparentToolButton(FluentIcon.LEFT_ARROW)
        self.prev_btn.clicked.connect(lambda: self._shift(-1))
        self.label = PushButton("")
        self.next_btn = TransparentToolButton(FluentIcon.RIGHT_ARROW)
        self.next_btn.clicked.connect(lambda: self._shift(1))
        today = PushButton("Hoy")
        today.clicked.connect(self._today)
        for w in (self.prev_btn, self.label, self.next_btn, today):
            nav.addWidget(w)
        nav.addStretch(1)
        self.v.addLayout(nav)
        card = Card(pad=14)
        row = QHBoxLayout()
        self.new_f = LineEdit()
        self.new_f.setPlaceholderText("Nuevo hábito (leer, ejercicio, repasar apuntes…)")
        self.new_f.setClearButtonEnabled(True)
        self.new_f.returnPressed.connect(self._add)
        row.addWidget(self.new_f, 1)
        btn = PrimaryPushButton(FluentIcon.ADD, "Agregar hábito")
        btn.clicked.connect(self._add)
        row.addWidget(btn)
        card.v.addLayout(row)
        self.v.addWidget(card)
        self.list_w = QWidget()
        self.list = QVBoxLayout(self.list_w)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(10)
        self.v.addWidget(self.list_w)
        self.v.addStretch(1)

    def signature(self):
        return super().signature() + (self.day,)

    def reload(self):
        if self.day > self.app.today():
            self.day = self.app.today()
        self.render()

    def _shift(self, n):
        self.day = min(self.app.today(), self.day + n * DAY)
        self.render()

    def _today(self):
        self.day = self.app.today()
        self.render()

    def _add(self):
        name = self.new_f.text().strip()
        if not name:
            return
        store = self.app.store
        if not any(h["name"].lower() == name.lower() and not h.get("removed") for h in store.data["habits"]):
            store.add_habit(name, self.app.today())
        self.new_f.clear()
        self.render()

    def _streak(self, hid):
        store, today = self.app.store, self.app.today()
        d = today if store.habit_done(today, hid) else today - DAY
        n = 0
        while store.habit_done(d, hid):
            n += 1
            d -= DAY
        return n

    def render(self):
        app = self.app
        store, today = app.store, app.today()
        self.label.setText(("Hoy · " if self.day == today else "") + date_long(self.day))
        self.next_btn.setEnabled(self.day < today)
        self.clear(self.list)
        habits = [h for h in store.data["habits"] if habit_active(h, self.day) or store.habit_done(self.day, h["id"])]
        if not habits:
            card = Card()
            card.add(muted("No hay hábitos para este día. Agrega los que quieras seguir. Si un día no marcas alguno, "
                           "tus estadísticas diarias te avisarán de que te faltó."))
            self.list.addWidget(card)
            return
        done_n = sum(1 for h in habits if store.habit_done(self.day, h["id"]))
        self.list.addWidget(CaptionLabel(f"{done_n} de {len(habits)} completados"))
        for h in habits:
            self._row(h)

    def _row(self, h):
        store, today = self.app.store, self.app.today()
        c = pal()
        done = store.habit_done(self.day, h["id"])
        card = Card(pad=12)
        row = QHBoxLayout()
        chk = CheckBox(h["name"])
        chk.setChecked(done)
        chk.stateChanged.connect(lambda st, hid=h["id"]: self._set(hid, st == Qt.Checked.value))
        row.addWidget(chk, 1)
        states = []
        for i in range(7):
            d = today - (6 - i) * DAY
            if store.habit_done(d, h["id"]):
                states.append("done")
            elif habit_active(h, d) and d < today:
                states.append("missed")
            else:
                states.append("none")
        row.addWidget(WeekDots(states))
        streak = self._streak(h["id"])
        lab = CaptionLabel(f"racha {streak}")
        if streak:
            colored(lab, c.accent)
        row.addWidget(lab)
        rem = TransparentToolButton(FluentIcon.DELETE)
        rem.clicked.connect(lambda _=False, hh=h: self._remove(hh))
        row.addWidget(rem)
        card.v.addLayout(row)
        self.list.addWidget(card)

    def _set(self, hid, done):
        self.app.store.set_habit(self.day, hid, done)
        self.render()

    def _remove(self, h):
        if confirm(self.app, "Quitar hábito",
                   f"«{h['name']}» dejará de exigirse desde hoy. El historial anterior se conserva en las estadísticas.",
                   "Quitar", danger=True):
            self.app.store.remove_habit(h["id"], self.app.today())
            self.render()
