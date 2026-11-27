from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import ScrollArea

from ..widgets import clear_layout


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

    def __init__(self, app, name):
        super().__init__()
        self.app = app
        self.setObjectName(name)
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setSpacing(0)
        self.scroll = ScrollArea(self)
        self.scroll.setWidgetResizable(True)
        self.scroll.enableTransparentBackground()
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

    def on_show(self):
        pass

    def refresh_live(self):
        pass
