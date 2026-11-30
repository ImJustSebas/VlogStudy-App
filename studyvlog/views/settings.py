import os

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QWidget
from qfluentwidgets import (ColorDialog, ComboBox, FluentIcon, InfoBar, InfoBarPosition, PushButton, SegmentedWidget,
                            SettingCard, SettingCardGroup, SwitchButton)

from .. import __version__
from ..theme import ACCENTS, valid_hex
from ..widgets import ColorDot, Stepper, confirm, info, muted
from .base import BaseView, set_combo


class SettingsView(BaseView):
    MAX_WIDTH = 860

    def __init__(self, app):
        super().__init__(app, "settings")
        self.body = QWidget()
        from PySide6.QtWidgets import QVBoxLayout
        self.body_l = QVBoxLayout(self.body)
        self.body_l.setContentsMargins(0, 0, 0, 0)
        self.body_l.setSpacing(18)
        self.v.addWidget(self.body)
        self.v.addStretch(1)

    def reload(self):
        self.rebuild(self.body_l, self.build())

    def group(self, title):
        g = SettingCardGroup(title)
        self.body_l.addWidget(g)
        return g

    def row(self, g, icon, title, desc, *widgets):
        c = SettingCard(icon, title, desc or "")
        for w in widgets:
            c.hBoxLayout.addWidget(w, 0, Qt.AlignRight)
        c.hBoxLayout.addSpacing(16)
        g.addSettingCard(c)
        return c

    def set(self, key, value):
        self.app.settings[key] = value
        self.app.store.save_settings()

    def nested(self, group, key, value):
        self.app.settings[group][key] = value
        self.app.store.save_settings()

    def switch(self, g, icon, title, desc, key, after=None):
        sw = SwitchButton()
        sw.setOnText("Sí")
        sw.setOffText("No")
        sw.setChecked(bool(self.app.settings[key]))

        def changed(v):
            self.set(key, v)
            if after:
                after()

        sw.checkedChanged.connect(changed)
        self.row(g, icon, title, desc, sw)

    def spin(self, g, icon, title, desc, getter, setter, lo, hi, step=1):
        sp = Stepper()
        sp.setRange(lo, hi)
        sp.setSingleStep(step)
        sp.setValue(int(getter()))
        sp.setMinimumWidth(130)
        sp.valueChanged.connect(setter)
        self.row(g, icon, title, desc, sp)

    def segmented(self, options, value, command):
        seg = SegmentedWidget()
        for key, label in options:
            seg.addItem(str(key), label, lambda _=False, k=key: command(k))
        seg.setCurrentItem(str(value))
        return seg

    def build(self):
        app = self.app
        s = app.settings
        F = FluentIcon

        g = self.group("Apariencia")
        self.row(g, F.CONSTRACT, "Tema", "Claro, oscuro o el mismo que tu sistema.",
                 self.segmented([("dark", "Oscuro"), ("light", "Claro"), ("system", "Sistema")], s["theme"],
                                self._set_theme))
        box = QWidget()
        lay = QHBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        for _name, col in ACCENTS:
            dot = ColorDot(col, 26, selected=col.lower() == s["accent"].lower())
            dot.setToolTip(_name)
            dot.clicked.connect(lambda c=col: self._set_accent(c))
            lay.addWidget(dot)
        more = PushButton("Otro…")
        more.clicked.connect(self._custom_accent)
        lay.addWidget(more)
        self.row(g, F.PALETTE, "Color de acento", "Botones, gráficas y resaltados.", box)
        self.row(g, F.FIT_PAGE, "Zoom de la interfaz", "Se aplica al reiniciar la aplicación.",
                 self.segmented([(0.9, "S"), (1.0, "M"), (1.15, "L"), (1.3, "XL")],
                                self._nearest_scale(s["font_scale"]), self._set_scale))
        start = ComboBox()
        set_combo(start, [("study", "Estudiar"), ("stats", "Estadísticas")],
                  s["start_page"] if s["start_page"] in ("study", "stats") else "study")
        start.currentIndexChanged.connect(lambda _: self.set("start_page", start.currentData()))
        self.row(g, F.HOME, "Pantalla de inicio", None, start)

        yield
        g = self.group("Estudio")
        self.spin(g, F.FLAG if hasattr(F, "FLAG") else F.CERTIFICATE, "Meta diaria (minutos)",
                  "0 desactiva la meta. Se muestra en Hoy y en las gráficas.",
                  lambda: s["daily_goal_min"], self._set_goal, 0, 1440, 15)
        self.spin(g, F.STOP_WATCH, "Pomodoro · trabajo (min)", None, lambda: s["pomodoro"]["work"],
                  lambda v: self.nested("pomodoro", "work", v), 1, 240, 5)
        self.spin(g, F.CAFE if hasattr(F, "CAFE") else F.PAUSE, "Pomodoro · descanso (min)", None,
                  lambda: s["pomodoro"]["break"], lambda v: self.nested("pomodoro", "break", v), 0, 120, 1)
        self.spin(g, F.SYNC, "Pomodoro · repeticiones", None, lambda: s["pomodoro"]["cycles"],
                  lambda v: self.nested("pomodoro", "cycles", v), 1, 24, 1)
        self.spin(g, F.DATE_TIME, "Temporizador · horas", None, lambda: s["timer"]["hours"],
                  lambda v: self.nested("timer", "hours", v), 0, 23, 1)
        self.spin(g, F.DATE_TIME, "Temporizador · minutos", None, lambda: s["timer"]["minutes"],
                  lambda v: self.nested("timer", "minutes", v), 0, 59, 5)

        yield
        g = self.group("Comportamiento")
        self.switch(g, F.SKIP_FORWARD, "Pasar solo entre trabajo y descanso",
                    "Si lo desactivas, el pomodoro espera a que pulses «Reanudar» en cada fase.", "auto_next")
        self.switch(g, F.MUSIC if hasattr(F, "MUSIC") else F.RINGER if hasattr(F, "RINGER") else F.INFO,
                    "Sonido al terminar una fase", None, "sound")
        self.switch(g, F.ZOOM_IN if hasattr(F, "ZOOM_IN") else F.INFO, "Traer la ventana al frente al terminar una fase",
                    None, "notify")
        self.switch(g, F.ACCEPT, "Confirmar antes de terminar una sesión", None, "confirm_stop")
        self.spin(g, F.HISTORY, "Duración mínima para guardar (segundos)", "Las sesiones más cortas no suman a tus totales.",
                  lambda: s["min_save_seconds"], lambda v: self.set("min_save_seconds", v), 0, 3600, 30)

        self.spin(g, F.HISTORY, "Pausar por inactividad (minutos)",
                  "Sin teclado ni ratón durante este tiempo, la sesión se pausa y ese rato no cuenta. "
                  "Un minuto antes recibes un aviso. Con un video en pantalla en una app que no sea de distracción, "
                  "no se pausa (máximo 90 min).",
                  lambda: s["idle_limit_min"], lambda v: self.set("idle_limit_min", v), 3, 60, 1)

        yield
        g = self.group("Registro de actividad")
        self.switch(g, F.APPLICATION, "Registrar las apps que usas al estudiar",
                    "Solo durante las sesiones y solo en este equipo: app, nombre del sitio web y canción de Spotify.",
                    "track_activity")

        yield
        g = self.group("Estadísticas")
        self.row(g, F.CALENDAR, "La semana empieza el", None,
                 self.segmented([(0, "Lunes"), (6, "Domingo")], s["week_start"], lambda v: self.set("week_start", v)))
        self.row(g, F.DATE_TIME, "Formato de hora", None,
                 self.segmented([("24h", "24 h"), ("12h", "12 h")], s["time_format"],
                                lambda v: self.set("time_format", v)))
        self.switch(g, F.CHAT, "Frases inteligentes", "Comparaciones y observaciones sobre tus datos.", "show_insights")
        self.switch(g, F.SPEED_HIGH, "Enfoque y patrones", "Índice de enfoque y comparaciones entre tus sesiones.",
                    "show_performance")
        self.switch(g, F.APPLICATION, "Apps y sitios", None, "show_apps")
        self.switch(g, F.HISTORY, "Línea de tiempo del día", None, "show_timeline")
        self.switch(g, F.PIE_SINGLE, "Distribución por hora", None, "show_hour_chart")
        self.switch(g, F.TAG, "Desglose por materia", None, "show_subjects")
        self.switch(g, F.TILES, "Lista de sesiones", None, "show_sessions")

        yield
        g = self.group("Seguimiento de hábitos")
        self.switch(g, F.HEART, "Activar seguimiento de hábitos",
                    "Activado: aparece la sección Hábitos y las estadísticas indican qué hábito te faltó cada día. "
                    "Desactivado: no se añade nada a las estadísticas.", "habits_enabled", after=app.sync_nav)

        yield
        g = self.group("Datos")
        self.row(g, F.FOLDER, "Carpeta de datos", f"Tus datos viven solo en este equipo: {app.store.folder}",
                 self._btn("Abrir carpeta", self._open_folder))
        self.row(g, F.DOWNLOAD, "Exportar sesiones", "Archivo CSV con todas tus sesiones.",
                 self._btn("Exportar CSV", self._export_csv))
        self.row(g, F.SAVE, "Respaldo", "Crea o restaura una copia completa de tus datos.",
                 self._btn("Crear respaldo", self._backup), self._btn("Importar", self._import))
        reset = self._btn("Borrar todo…", self._reset)
        reset.setStyleSheet("PushButton{color:#d94646}")
        self.row(g, F.DELETE, "Borrar todos los datos", "Sesiones, materias, hábitos, tareas y actividad. Los ajustes se conservan.", reset)
        self.body_l.addWidget(muted(f"StudyVlog {__version__}", wrap=False))

    def _btn(self, text, cmd):
        b = PushButton(text)
        b.clicked.connect(cmd)
        return b

    def _set_goal(self, value):
        self.set("daily_goal_min", value)
        self.app.request_analysis()

    def _set_theme(self, mode):
        self.set("theme", mode)
        self.app.apply_theme()

    def _set_accent(self, col):
        self.set("accent", col)
        self.app.apply_theme()

    def _custom_accent(self):
        dlg = ColorDialog(QColor(self.app.settings["accent"]), "Color de acento", self.app)
        if dlg.exec() and valid_hex(dlg.color.name()):
            self._set_accent(dlg.color.name())

    def _set_scale(self, v):
        self.set("font_scale", v)
        InfoBar.info("Zoom guardado", "Reinicia StudyVlog para aplicar el nuevo tamaño.", duration=3500,
                     position=InfoBarPosition.TOP_RIGHT, parent=self.app)

    @staticmethod
    def _nearest_scale(v):
        try:
            return min((0.9, 1.0, 1.15, 1.3), key=lambda x: abs(x - float(v)))
        except (TypeError, ValueError):
            return 1.0

    def _open_folder(self):
        try:
            os.startfile(self.app.store.folder)
        except (OSError, AttributeError):
            info(self.app, "Carpeta de datos", self.app.store.folder)

    def _export_csv(self):
        path, _ = QFileDialog.getSaveFileName(self.app, "Exportar CSV", "studyvlog.csv", "CSV (*.csv)")
        if path:
            try:
                self.app.store.export_csv(path)
                info(self.app, "Exportado", "Las sesiones se guardaron en el archivo CSV.")
            except OSError as e:
                info(self.app, "No se pudo exportar", str(e))

    def _backup(self):
        path, _ = QFileDialog.getSaveFileName(self.app, "Crear respaldo", "studyvlog-respaldo.json", "JSON (*.json)")
        if path:
            try:
                self.app.store.export_json(path)
                info(self.app, "Respaldo creado", "Puedes restaurarlo con «Importar».")
            except OSError as e:
                info(self.app, "No se pudo crear el respaldo", str(e))

    def _import(self):
        if self.app.engine.active:
            info(self.app, "Sesión en curso", "Termina o descarta la sesión actual antes de importar.")
            return
        path, _ = QFileDialog.getOpenFileName(self.app, "Importar respaldo", "", "JSON (*.json)")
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
        self.app.refresh_all()

    def _reset(self):
        if self.app.engine.active:
            info(self.app, "Sesión en curso", "Termina o descarta la sesión actual antes de borrar los datos.")
            return
        if confirm(self.app, "Borrar todos los datos",
                   "Se borrarán sesiones, materias, hábitos, tareas y actividad. Los ajustes se conservan. Antes se "
                   "guarda una copia de seguridad en la carpeta de datos.", "Borrar todo", danger=True):
            self.app.store.reset_all()
            self.app.last_result = None
            self.app.refresh_all()
