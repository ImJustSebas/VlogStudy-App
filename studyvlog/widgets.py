from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QIntValidator, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, ColorDialog, FluentIcon, LineEdit, MessageBoxBase,
                            PrimaryPushButton, PushButton, SimpleCardWidget, StrongBodyLabel, SubtitleLabel,
                            TitleLabel, ToolButton, qconfig)

from . import appearance, motion
from .theme import SUBJECT_COLORS, pal, valid_hex


def clear_layout(layout):
    while layout.count():
        item = layout.takeAt(0)
        w = item.widget()
        if w is not None:
            w.setParent(None)
            w.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


SECONDARY = ("#6b6b73", "#8e8e93")  # texto secundario en claro y en oscuro


def secondary(label):
    label.setTextColor(QColor(SECONDARY[0]), QColor(SECONDARY[1]))
    return label


def display(label, pixels, weight=QFont.DemiBold, tracking=-0.3):
    """Tipografía de titulares: más grande, algo más junta y con cifras de ancho fijo."""
    f = QFont([appearance.DISPLAY_FONT, "Segoe UI"])
    f.setPixelSize(pixels)
    f.setWeight(weight)
    f.setLetterSpacing(QFont.AbsoluteSpacing, tracking)
    f.setFeature(QFont.Tag("tnum"), 1)
    label.setFont(f)
    return label


def muted(text="", wrap=True):
    lab = secondary(CaptionLabel(text))
    lab.setWordWrap(wrap)
    return lab


def bullet(color, size=6, line=20):
    """Viñeta centrada en la primera línea del texto al que acompaña."""
    box = QWidget()
    box.setFixedSize(size, line)
    dot = ColorDot(color, size)
    dot.setParent(box)
    dot.move(0, (line - size) // 2)
    return box


def body(text="", wrap=True, bold=False):
    lab = StrongBodyLabel(text) if bold else BodyLabel(text)
    lab.setWordWrap(wrap)
    return lab


def colored(label, color):
    label.setTextColor(QColor(color), QColor(color))
    return label


def row_of(*widgets, spacing=8):
    w = QWidget()
    lay = QHBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(spacing)
    for x in widgets:
        lay.addWidget(x)
    return w


class Card(SimpleCardWidget):
    def __init__(self, pad=20, radius=appearance.CARD_RADIUS, parent=None):
        super().__init__(parent)
        self.setBorderRadius(radius)
        self.v = QVBoxLayout(self)
        self.v.setContentsMargins(pad, pad, pad, pad)
        self.v.setSpacing(8)

    def add(self, w, **kw):
        self.v.addWidget(w, **kw)
        return w

    def paintEvent(self, _):
        appearance.paint_card(self, self.getBorderRadius())

    def title(self, text, sub=None):
        row = QHBoxLayout()
        row.addWidget(display(StrongBodyLabel(text), 16, tracking=-0.1))
        row.addStretch(1)
        if sub:
            row.addWidget(secondary(CaptionLabel(sub)), 0, Qt.AlignVCenter)
        self.v.addLayout(row)
        self.v.addSpacing(4)


class Heading(QWidget):
    def __init__(self, text, sub=None):
        super().__init__()
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(display(TitleLabel(text), 32, QFont.Bold, -0.6))
        lay.addStretch(1)
        self.sub = secondary(CaptionLabel(sub or ""))
        lay.addWidget(self.sub, 0, Qt.AlignBottom)


class FlowGrid(QWidget):

    def __init__(self, min_col=220, gap=14, max_cols=6):
        super().__init__()
        self.min_col, self.gap, self.max_cols = min_col, gap, max_cols
        self.items, self._cols = [], 0
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(gap)

    def add(self, w, span=1):
        self.items.append((w, span))
        w.setParent(self)
        self._layout(max(1, self._cols), force=True)
        return w

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cols = max(1, min(self.max_cols, (e.size().width() + self.gap) // (self.min_col + self.gap)))
        if cols != self._cols:
            self._layout(cols)

    def _layout(self, cols, force=False):
        if cols == self._cols and not force:
            return
        self._cols = cols
        while self.grid.count():
            self.grid.takeAt(0)
        r = c = 0
        for w, span in self.items:
            span = min(span, cols)
            if c + span > cols:
                r, c = r + 1, 0
            self.grid.addWidget(w, r, c, 1, span)
            w.show()
            c += span
            if c >= cols:
                r, c = r + 1, 0
        for i in range(cols):
            self.grid.setColumnStretch(i, 1)


class StatCard(Card):
    def __init__(self, title, value="", sub="", delta="", delta_good=None):
        super().__init__(pad=18)
        self.v.setSpacing(6)
        self.v.addWidget(muted(title, wrap=False))
        row = QHBoxLayout()
        self.value_l = display(SubtitleLabel(value), 25)
        self.delta_l = CaptionLabel("")
        row.addWidget(self.value_l)
        row.addStretch(1)
        row.addWidget(self.delta_l, 0, Qt.AlignBottom)
        self.v.addLayout(row)
        self.sub_l = muted(sub)
        self.v.addWidget(self.sub_l)
        self.v.addStretch(1)
        self.delta_l.setText(delta)
        if delta_good is not None:
            colored(self.delta_l, pal().success if delta_good else pal().danger)


class Meter(motion.Reveal, QWidget):

    def __init__(self, value=0.0, color=None, height=8):
        super().__init__()
        self.init_reveal()
        self.value, self.color = value, color
        self.level = value
        self.setFixedHeight(height)
        qconfig.themeChanged.connect(self.update)
        qconfig.themeColorChanged.connect(self.update)

    def set(self, value, color=None):
        changed = value != self.value
        self.value, self.color = value, color
        if changed and self.isVisible():
            start = self.level
            motion.tween(self, "level", 500, lambda t: self._level(start + (self.value - start) * t))
        elif changed:
            self.level = value
        self.update()

    def _level(self, v):
        self.level = v
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = pal()
        r = QRectF(self.rect())
        rad = r.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c.track))
        p.drawRoundedRect(r, rad, rad)
        v = max(0.0, min(1.0, self.level)) * motion.out_cubic(self.shown_t)
        if v > 0:
            color = QColor(self.color or c.accent)
            fill = QLinearGradient(0, 0, max(r.height(), r.width() * v), 0)
            fill.setColorAt(0, color)
            fill.setColorAt(1, color.lighter(118))
            p.setBrush(fill)
            p.drawRoundedRect(QRectF(0, 0, max(r.height(), r.width() * v), r.height()), rad, rad)


class SplitBar(motion.Reveal, QWidget):
    def __init__(self, parts, height=12):
        super().__init__()
        self.init_reveal()
        self.parts = parts
        self.setFixedHeight(height)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        total = sum(v for _, v in self.parts) or 1
        w, h = self.width(), self.height()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        p.setClipPath(clip)
        x = 0.0
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(pal().track))
        p.drawRect(QRectF(0, 0, w, h))
        w *= motion.out_cubic(self.shown_t)
        for color, v in self.parts:
            nx = x + w * v / total
            p.setBrush(QColor(color))
            p.drawRect(QRectF(x, 0, nx - x + 0.5, h))
            x = nx


class ColorDot(QWidget):
    clicked = Signal()

    def __init__(self, color, size=28, selected=False):
        super().__init__()
        self.color, self.selected = color, selected
        self.hover = 0.0
        self.setFixedSize(size, size)
        self.setCursor(Qt.PointingHandCursor)

    def set_color(self, color):
        self.color = color
        self.update()

    # Solo crecen los puntos grandes, que son los pulsables.
    def enterEvent(self, e):
        if self.width() >= 26:
            self._hover_to(1.0)

    def leaveEvent(self, e):
        if self.hover:
            self._hover_to(0.0)

    def _hover_to(self, goal):
        start = self.hover
        motion.tween(self, "hover", 160, lambda t: self._set_hover(start + (goal - start) * t))

    def _set_hover(self, v):
        self.hover = v
        self.update()

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.clicked.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        m = 4 if self.selected else (3 - 2 * self.hover if self.width() >= 26 else 1)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(self.color))
        p.drawEllipse(QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m))
        if self.selected:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(pal().text), 2))
            p.drawEllipse(QRectF(1, 1, self.width() - 2, self.height() - 2))


class ChoiceDialog(MessageBoxBase):
    def __init__(self, parent, title, message, options):
        super().__init__(parent)
        self.value = None
        self.viewLayout.addWidget(SubtitleLabel(title))
        if message:
            lab = muted(message)
            lab.setMinimumWidth(340)
            self.viewLayout.addWidget(lab)
        self.yesButton.hide()
        self.cancelButton.hide()
        self.buttonLayout.addStretch(1)
        for text, value, kind in options:
            b = PrimaryPushButton(text) if kind == "primary" else PushButton(text)
            if kind == "danger":
                b.setStyleSheet("PushButton{background:#d94646;color:white;border:none;border-radius:5px;"
                                "padding:5px 12px}PushButton:hover{background:#e05a5a}")
            b.clicked.connect(lambda _=False, v=value: self._pick(v))
            self.buttonLayout.addWidget(b)

    def _pick(self, v):
        self.value = v
        self.accept()


def choice(parent, title, message, options):
    d = ChoiceDialog(parent, title, message, options)
    d.exec()
    return d.value


def confirm(parent, title, message, ok="Aceptar", danger=False):
    return bool(choice(parent, title, message, [("Cancelar", False, "ghost"),
                                                (ok, True, "danger" if danger else "primary")]))


def info(parent, title, message):
    choice(parent, title, message, [("Entendido", True, "primary")])


class TextDialog(MessageBoxBase):
    def __init__(self, parent, title, label, value="", ok="Guardar"):
        super().__init__(parent)
        self.viewLayout.addWidget(SubtitleLabel(title))
        self.viewLayout.addWidget(muted(label))
        self.edit = LineEdit()
        self.edit.setText(value)
        self.edit.setMinimumWidth(340)
        self.edit.returnPressed.connect(self.yesButton.click)
        self.viewLayout.addWidget(self.edit)
        self.yesButton.setText(ok)
        self.cancelButton.setText("Cancelar")
        self.edit.setFocus()
        self.edit.selectAll()

    def validate(self):
        return bool(self.edit.text().strip())


def ask_text(parent, title, label, value="", ok="Guardar"):
    d = TextDialog(parent, title, label, value, ok)
    return d.edit.text().strip() if d.exec() else None


class ColorPickDialog(MessageBoxBase):
    def __init__(self, parent, current):
        super().__init__(parent)
        self.chosen, self.current, self.win = None, current, parent
        self.viewLayout.addWidget(SubtitleLabel("Elige un color"))
        grid = QGridLayout()
        grid.setSpacing(8)
        for i, col in enumerate(SUBJECT_COLORS):
            dot = ColorDot(col, 34, selected=col.lower() == (current or "").lower())
            dot.clicked.connect(lambda c=col: self._pick(c))
            grid.addWidget(dot, i // 5, i % 5)
        self.viewLayout.addLayout(grid)
        more = PushButton("Otro color…")
        more.clicked.connect(self._custom)
        self.viewLayout.addWidget(more)
        self.yesButton.hide()
        self.buttonLayout.insertStretch(0, 1)
        self.cancelButton.setText("Cancelar")

    def _pick(self, c):
        self.chosen = c
        self.accept()

    def _custom(self):
        start = QColor(self.current if valid_hex(self.current or "") else "#6c7bff")
        dlg = ColorDialog(start, "Color personalizado", self.win)
        if dlg.exec():
            self._pick(dlg.color.name())


def pick_color(parent, current):
    d = ColorPickDialog(parent, current)
    d.exec()
    return d.chosen


class Stepper(QWidget):
    valueChanged = Signal(int)

    def __init__(self):
        super().__init__()
        self._lo, self._hi, self._step, self._val = 0, 100, 1, 0
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        self.minus = ToolButton(FluentIcon.REMOVE)
        self.plus = ToolButton(FluentIcon.ADD)
        self.edit = LineEdit()
        self.edit.setAlignment(Qt.AlignCenter)
        self.edit.setFixedWidth(72)
        self.edit.setValidator(QIntValidator(0, 99999))
        self.edit.editingFinished.connect(self._typed)
        self.minus.clicked.connect(lambda: self.setValue(self._val - self._step, True))
        self.plus.clicked.connect(lambda: self.setValue(self._val + self._step, True))
        for w in (self.minus, self.edit, self.plus):
            lay.addWidget(w)

    def setRange(self, lo, hi):
        self._lo, self._hi = lo, hi
        self.setValue(self._val)

    def setSingleStep(self, n):
        self._step = max(1, n)

    def value(self):
        self._typed()
        return self._val

    def setMinimumWidth(self, w):
        pass

    def _typed(self):
        try:
            v = int(self.edit.text())
        except ValueError:
            v = self._val
        self.setValue(v, True)

    def setValue(self, v, notify=False):
        v = max(self._lo, min(self._hi, int(v)))
        changed = v != self._val
        self._val = v
        self.edit.setText(str(v))
        if changed and notify:
            self.valueChanged.emit(v)
