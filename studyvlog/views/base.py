import json
import sys
import time

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import ScrollArea, isDarkTheme, themeColor

from .. import motion
from ..widgets import Card, clear_layout


def set_combo(combo, options, value=None):
    combo.blockSignals(True)
    combo.clear()
    idx = 0
    for i, (data, label) in enumerate(options):
        combo.addItem(label, userData=data)
        if data == value:
            idx = i
    combo.setCurrentIndex(idx)
    combo.blockSignals(False)


class BaseView(QWidget):
    MAX_WIDTH = 1000
    CHUNK = 0.008  # segundos de construcción entre fotogramas

    def __init__(self, app, name):
        super().__init__()
        self.app = app
        self.setObjectName(name)
        self._sig = None
        self._job = 0
        self._steps = None
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setSpacing(0)
        self.scroll = ScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.enableTransparentBackground()
        self.wheel = motion.SmoothWheel(self.scroll)
        self.outer.addWidget(self.scroll, 1)
        holder = QWidget()
        holder.setObjectName("holder")
        holder.setStyleSheet("QWidget#holder{background:transparent}")
        self.scroll.setWidget(holder)
        row = QHBoxLayout(holder)
        row.setContentsMargins(28, 22, 28, 30)
        self.page = QWidget()
        self.page.setMaximumWidth(self.MAX_WIDTH)
        row.addStretch(1)
        row.addWidget(self.page, 100)
        row.addStretch(1)
        self.v = QVBoxLayout(self.page)
        self.v.setContentsMargins(0, 0, 0, 0)
        self.v.setSpacing(16)
        self.v.setAlignment(self.v.alignment())

    def clear(self, layout):
        clear_layout(layout)

    def scroll_pos(self):
        return self.scroll.verticalScrollBar().value()

    def set_scroll(self, y):
        self.scroll.verticalScrollBar().setValue(y)

    def signature(self):
        """Cambia cuando cambia algo de lo que se dibuja; si no, la página se reutiliza tal cual."""
        app = self.app
        return (app.store.db.total_changes, app.store.rev, json.dumps(app.settings, sort_keys=True, default=str),
                id(app.analysis), app.analyzing, app.today(), app.engine.active, id(app.last_result),
                isDarkTheme(), themeColor().name())

    def mark_fresh(self):
        self._sig = self.signature()

    def on_show(self):
        if self._sig != self.signature():
            self.reload()
            self.mark_fresh()

    def reload(self):
        pass

    def refresh_live(self):
        pass

    def filled(self, layout, offset=0):
        """¿Ya hay contenido suficiente para cubrir lo visible?"""
        if not self.isVisible():
            return not offset and layout.count() >= 6
        motion.settle(layout.parentWidget())
        return layout.sizeHint().height() >= offset + self.scroll.viewport().height()

    def rebuild(self, layout, steps):
        """Rehace una lista conservando el desplazamiento."""
        y = self.scroll_pos()
        self.clear(layout)
        self.build_steps(steps, enough=lambda: self.filled(layout, y))
        if y:
            motion.settle(self)
            self.set_scroll(y)

    def build_steps(self, steps, enough=None, done=None):
        """Recorre un generador: lo visible al momento y el resto repartido entre fotogramas."""
        self._job += 1
        job, self._steps = self._job, steps
        for _ in steps:
            if enough and enough():
                QTimer.singleShot(0, lambda: self._continue(job, done))
                return
        self._steps = None
        if done:
            done()

    def _continue(self, job, done):
        if job != self._job:
            return
        if motion.busy():
            QTimer.singleShot(30, lambda: self._continue(job, done))
            return
        start = time.perf_counter()
        try:
            for _ in self._steps:
                if time.perf_counter() - start >= self.CHUNK:
                    QTimer.singleShot(4, lambda: self._continue(job, done))
                    return
        except Exception:
            self.app._report_exception(*sys.exc_info())
        self._steps = None
        if done:
            done()

    def entrance_blocks(self):
        """Widgets de la página que entran de forma escalonada."""
        blocks = []

        def visit(layout):
            for i in range(layout.count()):
                item = layout.itemAt(i)
                w = item.widget()
                if w is None:
                    if item.layout() is not None:
                        visit(item.layout())
                elif not w.isHidden():
                    # Los contenedores sin tarjeta propia se abren para animar cada tarjeta por separado.
                    inner = w.layout()
                    if inner is not None and not isinstance(w, Card) and w.findChild(Card) is not None:
                        visit(inner)
                    else:
                        blocks.append(w)

        visit(self.v)
        return blocks

    def animate_content(self, dx=0, dy=26):
        """Entrada del contenido tras un cambio dentro de la misma página."""
        if self.app.current_name == self.objectName():
            motion.enter(self, self.entrance_blocks, dx, dy, fade_base=False)
