import os
import tkinter as tk
from tkinter import colorchooser, filedialog

from .. import __version__
from ..theme import ACCENTS, blend, px, valid_hex
from ..widgets import Btn, Card, Dot, Lbl, Segmented, Select, Spin, Toggle, WrapLabel, confirm, info
from .base import BaseView


class SettingsView(BaseView):
    MAX_WIDTH = 820

    def __init__(self, parent, app):
        super().__init__(parent, app)
        self.page = self.make_page()
        self.heading(self.page, "Ajustes", "Todo se guarda al instante")
        self.build()

    def section(self, title):
        card = Card(self.page, self.t, pad=26)
        card.pack(fill="x", pady=(0, px(18)))
        Lbl(card.inner, self.t, title, 13, "bold", anchor="w").pack(fill="x", pady=(0, px(8)))
        return card.inner

    def subpanel(self, parent, title):
        t = self.t
        p = Card(parent, t, pad=18, radius=14, fill=blend(t.surface, t.bg, 0.55), outline=False)
        p.pack(fill="x", pady=(px(10), px(6)))
        Lbl(p.inner, t, title, 10, "bold", color=t.accent, anchor="w").pack(fill="x", pady=(0, px(4)))
        return p.inner

    def row(self, parent, label, desc=None):
        t = self.t
        bg = parent.cget("bg")
        r = tk.Frame(parent, bg=bg)
        r.pack(fill="x", pady=px(8))
        right = tk.Frame(r, bg=bg)
        right.pack(side="right", padx=(px(12), 0))
        left = tk.Frame(r, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        Lbl(left, t, label, 10, "bold", anchor="w").pack(fill="x")
        if desc:
            WrapLabel(left, t, desc, 9, color=t.muted).pack(fill="x")
        return right

    def set(self, key, value, rebuild=False):
        self.app.settings[key] = value
        self.app.store.save_settings()
        if rebuild:
            self.app.root.after(30, lambda: self.app.rebuild("settings"))

    def toggle_row(self, parent, label, desc, key, rebuild=False):
        Toggle(self.row(parent, label, desc), self.t, self.app.settings[key],
               lambda v: self.set(key, v, rebuild)).pack()

    def spin_row(self, parent, label, desc, getter, setter, lo, hi, step=1, width=5):
        sp = Spin(self.row(parent, label, desc), self.t, getter(), lo, hi, step, width=width,
                  command=lambda v: setter(v))
        sp.pack()

    def nested(self, group, key, value):
        self.app.settings[group][key] = value
        self.app.store.save_settings()

    def build(self):
        t, app = self.t, self.app
        s = app.settings

        c = self.section("Apariencia")
        Segmented(self.row(c, "Tema", "Claro, oscuro o el mismo que tu sistema."), t,
                  [("dark", "Oscuro"), ("light", "Claro"), ("system", "Sistema")], s["theme"],
                  lambda v: self.set("theme", v, True)).pack()
        acc_row = self.row(c, "Color de acento", "Botones, gráficas y resaltados.")
        sw_box = tk.Frame(acc_row, bg=t.surface)
        sw_box.pack()
        for name, col in ACCENTS:
            sel = col.lower() == s["accent"].lower()
            Dot(sw_box, t, col, 26, selected=sel, command=lambda cc=col: self.set("accent", cc, True)).pack(
                side="left", padx=px(3))
        Btn(sw_box, t, "Otro…", self._custom_accent, "ghost", pady=2, padx=8, weight="normal").pack(side="left", padx=px(6))
        Segmented(self.row(c, "Tamaño del texto"), t,
                  [(0.9, "S"), (1.0, "M"), (1.15, "L"), (1.3, "XL")], self._nearest_scale(s["font_scale"]),
                  lambda v: self.set("font_scale", v, True)).pack()
        Select(self.row(c, "Pantalla de inicio"), t, [("study", "Estudiar"), ("stats", "Estadísticas")],
               s["start_page"] if s["start_page"] in ("study", "stats") else "study",
               lambda v: self.set("start_page", v), width=14).pack()

        c = self.section("Estudio")
        self.spin_row(c, "Meta diaria (minutos)", "0 desactiva la meta. Se muestra en Hoy y en las gráficas.",
                      lambda: s["daily_goal_min"], lambda v: self.set("daily_goal_min", v), 0, 1440, 15)
        pm = self.subpanel(c, "POMODORO POR DEFECTO")
        self.spin_row(pm, "Minutos de trabajo", None, lambda: s["pomodoro"]["work"],
                      lambda v: self.nested("pomodoro", "work", v), 1, 240, 5)
        self.spin_row(pm, "Minutos de descanso", None, lambda: s["pomodoro"]["break"],
                      lambda v: self.nested("pomodoro", "break", v), 0, 120, 1)
        self.spin_row(pm, "Repeticiones", None, lambda: s["pomodoro"]["cycles"],
                      lambda v: self.nested("pomodoro", "cycles", v), 1, 24, 1)
        tm = self.subpanel(c, "TEMPORIZADOR POR DEFECTO")
        self.spin_row(tm, "Horas", None, lambda: s["timer"]["hours"],
                      lambda v: self.nested("timer", "hours", v), 0, 23, 1)
        self.spin_row(tm, "Minutos", None, lambda: s["timer"]["minutes"],
                      lambda v: self.nested("timer", "minutes", v), 0, 59, 5)
        gp = self.subpanel(c, "COMPORTAMIENTO")
        c = gp
        self.toggle_row(c, "Pasar solo entre trabajo y descanso",
                        "Si lo desactivas, el pomodoro espera a que pulses «Reanudar» en cada fase.", "auto_next")
        self.toggle_row(c, "Sonido al terminar una fase", None, "sound")
        self.toggle_row(c, "Traer la ventana al frente al terminar una fase", None, "notify")
        self.toggle_row(c, "Confirmar antes de terminar una sesión", None, "confirm_stop")
        self.spin_row(c, "Duración mínima para guardar (segundos)",
                      "Las sesiones más cortas no se registran.", lambda: s["min_save_seconds"],
                      lambda v: self.set("min_save_seconds", v), 0, 3600, 30)

        c = self.section("Estadísticas")
        Segmented(self.row(c, "La semana empieza el"), t, [(0, "Lunes"), (6, "Domingo")], s["week_start"],
                  lambda v: self.set("week_start", v)).pack()
        Segmented(self.row(c, "Formato de hora"), t, [("24h", "24 h"), ("12h", "12 h")], s["time_format"],
                  lambda v: self.set("time_format", v)).pack()
        self.toggle_row(c, "Frases inteligentes", "Comparaciones y observaciones sobre tus datos.", "show_insights")
        self.toggle_row(c, "Línea de tiempo del día", None, "show_timeline")
        self.toggle_row(c, "Distribución por hora", None, "show_hour_chart")
        self.toggle_row(c, "Desglose por materia", None, "show_subjects")
        self.toggle_row(c, "Lista de sesiones", None, "show_sessions")

        c = self.section("Seguimiento de hábitos")
        self.toggle_row(c, "Activar seguimiento de hábitos",
                        "Activado: aparece la sección Hábitos y las estadísticas indican qué hábito te faltó cada día. "
                        "Desactivado: no se añade nada a las estadísticas.", "habits_enabled", rebuild=True)

        c = self.section("Datos")
        WrapLabel(c, t, f"Tus datos viven solo en este equipo:\n{app.store.folder}", 9, color=t.muted).pack(fill="x",
                                                                                                             pady=(0, px(8)))
        box = tk.Frame(c, bg=t.surface)
        box.pack(fill="x")
        for text, cmd, kind in (("Abrir carpeta", self._open_folder, "ghost"),
                                ("Exportar CSV", self._export_csv, "ghost"),
                                ("Crear respaldo", self._backup, "ghost"),
                                ("Importar respaldo", self._import, "ghost"),
                                ("Borrar todo…", self._reset, "danger")):
            Btn(box, t, text, cmd, kind, pady=7, weight="normal").pack(side="left", padx=(0, px(8)), pady=px(3))
        Lbl(c, t, f"StudyVlog {__version__}", 9, color=t.muted, anchor="w").pack(fill="x", pady=(px(12), 0))

    def _nearest_scale(self, v):
        try:
            return min((0.9, 1.0, 1.15, 1.3), key=lambda x: abs(x - float(v)))
        except (TypeError, ValueError):
            return 1.0

    def _custom_accent(self):
        rgb, col = colorchooser.askcolor(color=self.app.settings["accent"], parent=self.app.root,
                                         title="Color de acento")
        if col and valid_hex(col):
            self.set("accent", col, True)

    def _open_folder(self):
        try:
            os.startfile(self.app.store.folder)
        except (OSError, AttributeError):
            info(self.app, "Carpeta de datos", self.app.store.folder)

    def _export_csv(self):
        path = filedialog.asksaveasfilename(parent=self.app.root, defaultextension=".csv", initialfile="studyvlog.csv",
                                            filetypes=[("CSV", "*.csv")])
        if path:
            try:
                self.app.store.export_csv(path)
                info(self.app, "Exportado", "Las sesiones se guardaron en el archivo CSV.")
            except OSError as e:
                info(self.app, "No se pudo exportar", str(e))

    def _backup(self):
        path = filedialog.asksaveasfilename(parent=self.app.root, defaultextension=".json",
                                            initialfile="studyvlog-respaldo.json", filetypes=[("JSON", "*.json")])
        if path:
            try:
                self.app.store.export_json(path)
                info(self.app, "Respaldo creado", "Puedes restaurarlo con «Importar respaldo».")
            except OSError as e:
                info(self.app, "No se pudo crear el respaldo", str(e))

    def _import(self):
        path = filedialog.askopenfilename(parent=self.app.root, filetypes=[("JSON", "*.json")])
        if not path:
            return
        if not confirm(self.app, "Importar respaldo",
                       "Se reemplazarán tus datos actuales por los del respaldo (antes se crea una copia de seguridad "
                       "automática en la carpeta de datos).", "Importar", danger=True):
            return
        try:
            self.app.store.import_json(path)
        except (OSError, ValueError) as e:
            info(self.app, "No se pudo importar", f"El archivo no es un respaldo válido.\n{e}")
            return
        self.app.rebuild("settings")

    def _reset(self):
        if self.app.engine.active:
            info(self.app, "Sesión en curso", "Termina o descarta la sesión actual antes de borrar los datos.")
            return
        if confirm(self.app, "Borrar todos los datos",
                   "Se borrarán sesiones, materias y hábitos. Los ajustes se conservan. Antes se guarda una copia de "
                   "seguridad en la carpeta de datos.", "Borrar todo", danger=True):
            self.app.store.reset_all()
            self.app.last_result = None
            self.app.rebuild("settings")
