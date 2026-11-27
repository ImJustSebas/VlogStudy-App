import datetime as dt
import tkinter as tk

from ..stats import habit_active
from ..theme import blend, px
from ..util import date_long
from ..widgets import Btn, Card, Check, Field, Lbl, WrapLabel, confirm
from .base import BaseView

DAY = dt.timedelta(days=1)


class HabitsView(BaseView):
    def __init__(self, parent, app):
        super().__init__(parent, app)
        t = self.t
        self.day = app.today()
        self.page = self.make_page()
        self.heading(self.page, "Hábitos")
        nav = tk.Frame(self.page, bg=t.bg)
        nav.pack(fill="x", pady=(0, px(12)))
        Btn(nav, t, "◀", lambda: self._shift(-1), "ghost", padx=12, pady=6).pack(side="left")
        self.label = Btn(nav, t, "", None, "soft", pady=6)
        self.label.pack(side="left", padx=px(6))
        self.next_btn = Btn(nav, t, "▶", lambda: self._shift(1), "ghost", padx=12, pady=6)
        self.next_btn.pack(side="left")
        Btn(nav, t, "Hoy", self._today, "ghost", pady=6).pack(side="left", padx=px(6))
        card = Card(self.page, t, pad=16)
        card.pack(fill="x", pady=(0, px(16)))
        row = tk.Frame(card.inner, bg=t.surface)
        row.pack(fill="x")
        self.new_f = Field(row, t, "", width=20, on_enter=self._add)
        self.new_f.pack(side="left", fill="x", expand=True)
        Btn(row, t, "+ Agregar hábito", self._add, "primary", pady=7).pack(side="left", padx=(px(8), 0))
        self.list_frame = tk.Frame(self.page, bg=t.bg)
        self.list_frame.pack(fill="x")

    def on_show(self):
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
        name = self.new_f.get()
        if not name:
            return
        store = self.app.store
        if any(h["name"].lower() == name.lower() and not h.get("removed") for h in store.data["habits"]):
            self.new_f.set("")
            return
        store.add_habit(name, self.app.today())
        self.new_f.set("")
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
        t, app = self.t, self.app
        store, today = app.store, app.today()
        self.label.configure(text=("Hoy · " if self.day == today else "") + date_long(self.day))
        self.next_btn.set_disabled(self.day >= today)
        for w in self.list_frame.winfo_children():
            w.destroy()
        habits = [h for h in store.data["habits"] if habit_active(h, self.day) or store.habit_done(self.day, h["id"])]
        if not habits:
            card = Card(self.list_frame, t)
            card.pack(fill="x")
            WrapLabel(card.inner, t, "No hay hábitos para este día. Agrega los que quieras seguir (leer, ejercicio, "
                                     "repasar apuntes…). Si un día no marcas alguno, tus estadísticas diarias te "
                                     "avisarán de que te faltó.", 10, color=t.muted).pack(fill="x")
            return
        done_n = sum(1 for h in habits if store.habit_done(self.day, h["id"]))
        Lbl(self.list_frame, t, f"{done_n} de {len(habits)} completados", 10, color=t.muted,
            anchor="w").pack(fill="x", pady=(0, px(6)))
        for h in habits:
            self._row(h)

    def _row(self, h):
        t, store, today = self.t, self.app.store, self.app.today()
        done = store.habit_done(self.day, h["id"])
        card = Card(self.list_frame, t, pad=16, radius=14)
        card.pack(fill="x", pady=(0, px(10)))
        row = tk.Frame(card.inner, bg=t.surface)
        row.pack(fill="x")
        Check(row, t, done, lambda v, hid=h["id"]: self._set(hid, v)).pack(side="left", padx=(0, px(14)))
        name = Lbl(row, t, h["name"], 11, "bold" if not done else "normal", anchor="w",
                   color=t.muted if done else t.text)
        name.pack(side="left", fill="x", expand=True)
        Btn(row, t, "✕", lambda hh=h: self._remove(hh), "plain", padx=10, pady=4).pack(side="right")
        streak = self._streak(h["id"])
        Lbl(row, t, f"racha {streak}", 9, "bold", color=t.accent if streak else t.muted).pack(side="right", padx=px(8))
        dots = tk.Canvas(row, width=px(7 * 16), height=px(16), bg=t.surface, highlightthickness=0)
        dots.pack(side="right", padx=px(6))
        for i in range(7):
            d = today - (6 - i) * DAY
            x = i * px(16) + px(2)
            if store.habit_done(d, h["id"]):
                col, out = t.success, t.success
            elif habit_active(h, d) and d < today:
                col, out = t.tint(t.danger, 0.35), t.danger
            else:
                col, out = t.surface, t.border
            dots.create_oval(x, px(2), x + px(11), px(13), fill=col, outline=out)

    def _set(self, hid, done):
        self.app.store.set_habit(self.day, hid, done)
        self.render()

    def _remove(self, h):
        if confirm(self.app, "Quitar hábito",
                   f"«{h['name']}» dejará de exigirse desde hoy. El historial anterior se conserva en las estadísticas.",
                   "Quitar", danger=True):
            self.app.store.remove_habit(h["id"], self.app.today())
            self.render()
