import calendar
import datetime as dt
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QConicalGradient, QFont, QFontMetrics, QLinearGradient, QPainter, QPainterPath,
                           QPen)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget
from qfluentwidgets import qconfig

from . import appearance, motion
from .theme import blend, pal, readable_on
from .util import DIAS_INICIAL, fmt_clock, fmt_dur, fmt_hour_label


def nice_step(vmax, target=4):
    if vmax <= 0:
        return 1
    raw = vmax / target
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


def font(px, bold=False):
    f = QFont([appearance.TEXT_FONT, "Segoe UI"])
    f.setPixelSize(int(px))
    f.setBold(bold)
    return f


def timer_text(p, x, y, s, color, px):
    """Cifras grandes y finas, de ancho fijo para que el reloj no tiemble al cambiar."""
    f = QFont([appearance.DISPLAY_FONT, "Segoe UI"])
    f.setPixelSize(int(px))
    f.setWeight(QFont.Light)
    f.setLetterSpacing(QFont.AbsoluteSpacing, -1.0)
    f.setFeature(QFont.Tag("tnum"), 1)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QRectF(x - 300, y - px, 600, px * 2), Qt.AlignCenter, s)


def bar(p, x0, y0, x1, y1, r, color):
    """Barra con la parte superior redondeada y un degradado suave."""
    r = min(r, (x1 - x0) / 2, y1 - y0)
    path = QPainterPath()
    path.moveTo(x0, y1)
    path.lineTo(x0, y0 + r)
    path.quadTo(x0, y0, x0 + r, y0)
    path.lineTo(x1 - r, y0)
    path.quadTo(x1, y0, x1, y0 + r)
    path.lineTo(x1, y1)
    path.closeSubpath()
    base = QColor(color)
    fill = QLinearGradient(0, y0, 0, y1)
    fill.setColorAt(0, base.lighter(115))
    fill.setColorAt(1, base)
    p.setPen(Qt.NoPen)
    p.fillPath(path, fill)


def rr(p, x0, y0, x1, y1, r, fill, outline=None, width=1):
    p.setBrush(QColor(fill) if fill else Qt.NoBrush)
    p.setPen(QPen(QColor(outline), width) if outline else Qt.NoPen)
    p.drawRoundedRect(QRectF(x0, y0, x1 - x0, y1 - y0), r, r)


def text(p, x, y, s, color, px=11, bold=False, align="center"):
    p.setFont(font(px, bold))
    p.setPen(QColor(color))
    w, h = 400, max(40, int(px * 1.6))
    flags = {"center": Qt.AlignCenter, "left": Qt.AlignLeft | Qt.AlignVCenter,
             "right": Qt.AlignRight | Qt.AlignVCenter}[align]
    left = {"center": x - w / 2, "left": x, "right": x - w}[align]
    p.drawText(QRectF(left, y - h / 2, w, h), int(flags), s)


class Chart(motion.Reveal, QWidget):
    def __init__(self, height=200):
        super().__init__()
        self.init_reveal()
        self.hover_rect, self.hover = None, 0.0
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(height)
        self.setMouseTracking(True)
        self.hits = []
        qconfig.themeChanged.connect(self.update)
        qconfig.themeColorChanged.connect(self.update)

    def paintEvent(self, _):
        self.hits = []
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if self.width() > 30 and self.height() > 20:
            c = pal()
            if self.hover_rect and self.hover > 0:
                glow = QColor(c.text)
                glow.setAlphaF(0.07 * self.hover)
                p.setPen(Qt.NoPen)
                p.setBrush(glow)
                p.drawRoundedRect(self.hover_rect, 7, 7)
            self.draw(p, self.width(), self.height(), c)

    def stagger(self, index, count, span=0.45):
        """Avance de un elemento cuando varios entran uno tras otro."""
        delay = span * index / max(1, count - 1)
        return motion.out_cubic(motion.clamp((self.shown_t - delay) / (1 - span)))

    def _hover_on(self, rect):
        if rect is None:
            if self.hover_rect:
                start = self.hover
                motion.tween(self, "hover", 220, lambda t: self._set_hover(start * (1 - t)))
        elif rect != self.hover_rect or self.hover < 1:
            start = self.hover if rect == self.hover_rect else 0.0
            self.hover_rect = rect
            motion.tween(self, "hover", 160, lambda t: self._set_hover(start + (1 - start) * t))

    def _set_hover(self, v):
        self.hover = v
        self.update()

    def draw(self, p, w, h, c):
        raise NotImplementedError

    def empty(self, p, w, h, c, msg="Sin datos de estudio en este periodo"):
        text(p, w / 2, h / 2, msg, c.muted, 13)

    def mouseMoveEvent(self, e):
        pos = e.position()
        for x0, y0, x1, y1, tip in reversed(self.hits):
            if x0 <= pos.x() <= x1 and y0 <= pos.y() <= y1:
                QToolTip.showText(e.globalPosition().toPoint(), tip, self)
                self._hover_on(QRectF(x0, y0, x1 - x0, y1 - y0))
                return
        QToolTip.hideText()
        self._hover_on(None)

    def leaveEvent(self, _):
        QToolTip.hideText()
        self._hover_on(None)


class BarChart(Chart):
    def __init__(self, items=None, goal=None, height=210):
        super().__init__(height)
        self.items, self.goal = items or [], goal

    def draw(self, p, w, h, c):
        items = self.items
        totals = [sum(s[1] for s in it["stack"]) for it in items]
        vmax = max(totals + [self.goal or 0, 0])
        if not items or max(totals) <= 0:
            return self.empty(p, w, h, c)
        use_h = vmax >= 2.5 * 3600
        unit = 3600.0 if use_h else 60.0
        step = nice_step(vmax / unit, 4)
        top_val = math.ceil(vmax / unit / step) * step
        ymax = top_val * unit
        left, right, top, bottom = 46, 8, 10, 26
        pw, ph = w - left - right, h - top - bottom
        if pw <= 10 or ph <= 10:
            return
        v = 0.0
        while v <= top_val + 1e-9:
            y = top + ph - ph * (v * unit / ymax)
            p.setPen(QPen(QColor(c.grid if v else c.border), 1))
            p.drawLine(QPointF(left, y), QPointF(w - right, y))
            text(p, left - 6, y, f"{v:g} {'h' if use_h else 'm'}", c.muted, 10, align="right")
            v += step
        slot = pw / len(items)
        bw = max(3, min(slot * 0.68, 54))
        max_len = max(len(str(it["label"])) for it in items)
        every = max(1, math.ceil((max_len * 7 + 6) / slot))
        base = top + ph
        r = min(6, bw / 2)
        for i, it in enumerate(items):
            cx = left + slot * (i + 0.5)
            y_base, segs = base, []
            for color, secs, _n in it["stack"]:
                if secs <= 0:
                    continue
                hh = max(2.0, ph * secs / ymax) * self.stagger(i, len(items))
                col = blend(c.card, color, 0.35) if it.get("dim") else color
                segs.append((col, y_base - hh, y_base))
                y_base -= hh
            for k in range(len(segs) - 1, -1, -1):
                col, y0, y1 = segs[k]
                if k == len(segs) - 1 and y1 - y0 >= 3:
                    bar(p, cx - bw / 2, y0, cx + bw / 2, y1, r, col)
                else:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(col))
                    p.drawRect(QRectF(cx - bw / 2, y0, bw, y1 - y0))
            if i % every == 0 or it.get("bold"):
                text(p, cx, h - bottom / 2 + 2, str(it["label"]), c.accent if it.get("bold") else c.muted, 10,
                     bool(it.get("bold")))
            tip = it.get("tip") or f"{it['label']}: {fmt_dur(totals[i])}"
            self.hits.append((cx - slot / 2, top, cx + slot / 2, top + ph + 20, tip))
        p.setPen(QPen(QColor(c.border), 1))
        p.drawLine(QPointF(left, base), QPointF(w - right, base))
        if self.goal and self.goal <= ymax:
            y = top + ph - ph * (self.goal / ymax)
            p.setPen(QPen(QColor(c.warn), 1, Qt.DashLine))
            p.drawLine(QPointF(left, y), QPointF(w - right, y))
            text(p, w - right - 2, y - 8, "meta", c.warn, 10, align="right")


class TimelineChart(Chart):
    def __init__(self, slices=None, colors=None, time_fmt="24h", height=130):
        super().__init__(height)
        self.slices, self.colors, self.time_fmt = slices or [], colors or {}, time_fmt

    def draw(self, p, w, h, c):
        sl = self.slices
        if not sl:
            return self.empty(p, w, h, c, "Sin sesiones este día")
        first, last = min(s.start for s in sl), max(s.end for s in sl)
        day0 = dt.datetime.combine(first.date(), dt.time.min)
        fh = (first - day0).total_seconds() / 3600
        lh = (last - day0).total_seconds() / 3600
        lo = max(0, min(6, math.floor(fh)))
        hi = min(24, max(22, math.ceil(lh)))
        left, right = 14, 14
        pw, span = w - left - right, hi - lo

        def xpos(hours):
            return left + pw * (hours - lo) / span

        y0, y1 = 38, h - 30
        rr(p, left, y0, left + pw, y1, 8, c.track)
        every = 1 if pw / span >= 34 else 2 if pw / span >= 18 else 3
        for hr in range(lo, hi + 1):
            x = xpos(hr)
            p.setPen(QPen(QColor(c.border), 1))
            p.drawLine(QPointF(x, y0), QPointF(x, y1))
            if (hr - lo) % every == 0:
                text(p, x, y1 + 11, fmt_hour_label(hr, self.time_fmt), c.muted, 10)
        p.save()
        p.setClipRect(QRectF(0, 0, left + pw * motion.out_cubic(self.shown_t) + 1, h))
        for s in sorted(sl, key=lambda s: s.start):
            a = (s.start - day0).total_seconds() / 3600
            b = (s.end - day0).total_seconds() / 3600
            col = self.colors.get(s.subject_id) or c.accent
            x0, x1 = xpos(a), max(xpos(a) + 2, xpos(b))
            rr(p, x0, y0 + 2, x1, y1 - 2, 6, col)
            self.hits.append((x0, y0, x1, y1, f"{fmt_clock(s.start, self.time_fmt)} – "
                                                f"{fmt_clock(s.end, self.time_fmt)}\n{fmt_dur(s.secs)}"))
        p.restore()
        p.setOpacity(motion.clamp((self.shown_t - 0.4) / 0.6))
        ys = 20
        xa, xb = xpos(fh), xpos(lh)
        p.setPen(QPen(QColor(c.muted), 2))
        p.drawLine(QPointF(xa, ys), QPointF(xb, ys))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c.text))
        for x in (xa, xb):
            p.drawEllipse(QPointF(x, ys), 3.5, 3.5)
        label = f"{fmt_clock(first, self.time_fmt)}  →  {fmt_clock(last, self.time_fmt)}"
        # El rótulo no debe salirse cuando la sesión está pegada a un borde.
        half = QFontMetrics(font(11, True)).horizontalAdvance(label) / 2 + 2
        text(p, min(max((xa + xb) / 2, half), w - half), ys - 11, label,
             c.text, 11, True)


class MonthHeatmap(Chart):
    HEAD, GAP = 22, 4

    def __init__(self, month_first=None, totals=None, week_start=0, ref=None, today=None):
        super().__init__(220)
        self.month_first = month_first or dt.date.today().replace(day=1)
        self.totals, self.week_start, self.ref = totals or {}, week_start, ref
        self.today = today or dt.date.today()
        self._weeks = calendar.Calendar(week_start).monthdatescalendar(self.month_first.year, self.month_first.month)
        self._fit(600)

    @staticmethod
    def _cell(w):
        return max(22, min(58, (w - 24) / 7))

    def _fit(self, w):
        need = int(self.HEAD + len(self._weeks) * (self._cell(w) + self.GAP))
        if self.height() != need:
            self.setFixedHeight(need)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit(e.size().width())

    def draw(self, p, w, h, c):
        gap, head = self.GAP, self.HEAD
        cell = self._cell(w)
        x0 = (w - (cell * 7 + gap * 6)) / 2
        for i in range(7):
            text(p, x0 + i * (cell + gap) + cell / 2, head / 2, DIAS_INICIAL[(self.week_start + i) % 7],
                 c.muted, 10, True)
        ref = self.ref or max(self.totals.values(), default=0) or 3600
        for r, wk in enumerate(self._weeks):
            for ci, day in enumerate(wk):
                if day.month != self.month_first.month:
                    continue
                x, y = x0 + ci * (cell + gap), head + r * (cell + gap)
                secs = self.totals.get(day, 0.0)
                fill = blend(c.track, c.accent, 0.25 + 0.75 * min(1.0, secs / ref)) if secs >= 60 else c.track
                fg = readable_on(fill) if secs >= 60 else c.muted
                grow = self.stagger(r + ci, len(self._weeks) + 6, 0.65)
                p.setOpacity(grow)
                inset = cell * 0.22 * (1 - grow)
                rr(p, x + inset, y + inset, x + cell - inset, y + cell - inset, 9, fill,
                   c.accent if day == self.today else None, 2)
                big = cell > 36 and secs >= 60
                text(p, x + cell / 2, y + cell / 2 - (6 if big else 0), str(day.day), fg, 11 if cell > 30 else 10, True)
                if big:
                    text(p, x + cell / 2, y + cell / 2 + 10, fmt_dur(secs), fg, 9)
                self.hits.append((x, y, x + cell, y + cell, f"{day.day}/{day.month}: {fmt_dur(secs)}"))


class Ring(QWidget):
    """Anillo de la sesión: el arco se desliza entre valores, cambia de color con suavidad y respira en pausa."""

    def __init__(self, height=300):
        super().__init__()
        self.setMinimumHeight(height)
        self.progress, self.color = 0.0, None
        self.main, self.sub = "00:00", ""
        self.shown, self.paint_color = 0.0, None
        self.breath, self.breathing = 0.0, False
        qconfig.themeChanged.connect(self.update)
        qconfig.themeColorChanged.connect(self.update)

    def update_state(self, progress, main, sub, color, paused=False):
        if (progress, main, sub, color, paused) == (self.progress, self.main, self.sub, self.color, self.breathing):
            return
        moved, recolored = progress != self.progress, color != self.color
        old_color = self.paint_color or QColor(color)
        self.progress, self.main, self.sub, self.color = progress, main, sub, color
        if moved:
            self._slide(600)
        if recolored:
            goal = QColor(color)
            motion.tween(self, "color", 450, lambda t: self._tint(old_color, goal, t))
        if paused != self.breathing:
            self.breathing = paused
            self._breathe()
        self.update()

    def _slide(self, ms, delay=0):
        start, goal = self.shown, self.progress
        motion.tween(self, "arc", ms, lambda t: self._arc(start + (goal - start) * t), delay)

    def _arc(self, v):
        self.shown = v
        self.update()

    def _tint(self, a, b, t):
        self.paint_color = QColor.fromRgbF(*(x + (y - x) * t for x, y in
                                             zip(a.getRgbF()[:3], b.getRgbF()[:3])))
        self.update()

    def _breathe(self):
        if not self.breathing:
            motion.cancel(self, "breath")
            self.breath = 0.0
        elif self.isVisible():
            self.breath_time = 0.0
            motion.loop(self, "breath", self._breath_step)

    def _breath_step(self, dt):
        self.breath_time += dt
        self.breath = (1 - math.cos(self.breath_time * 2 * math.pi / 3.2)) / 2
        self.update()
        return self.breathing and self.isVisible() and not self.window().isMinimized()

    def showEvent(self, e):
        super().showEvent(e)
        if not e.spontaneous():
            self.shown = 0.0
            self._slide(900, 200)
        self._breathe()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        c = pal()
        w, h = self.width(), self.height()
        size = min(w, h) - 16
        if size < 60:
            return
        cx, cy = w / 2, h / 2
        thick = max(10, int(size * 0.055))
        box = QRectF(cx - size / 2 + thick / 2, cy - size / 2 + thick / 2, size - thick, size - thick)
        pen = QPen(QColor(c.track), thick)
        pen.setCapStyle(Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(box, 0, 360 * 16)
        value = min(1.0, self.shown)
        if value > 0.001:
            color = QColor(self.paint_color or self.color or c.accent)
            span = int(-360 * 16 * value)
            halo = QColor(color)
            for extra, alpha in ((14, 0.05), (7, 0.10)):
                halo.setAlphaF(alpha * (1 + 0.8 * self.breath))
                pen.setColor(halo)
                pen.setWidthF(thick + extra)
                p.setPen(pen)
                p.drawArc(box, 90 * 16, span)
            # Degradado que se aclara hacia la punta del arco.
            gradient = QConicalGradient(box.center(), 90)
            light = color.lighter(135)
            gradient.setColorAt(0.0, color)
            gradient.setColorAt(max(0.0, 1 - value), light)
            gradient.setColorAt(1.0, color)
            pen.setBrush(gradient)
            pen.setWidthF(thick)
            p.setPen(pen)
            p.drawArc(box, 90 * 16, span)
            angle = math.radians(90 - 360 * value)
            radius = box.width() / 2
            tip = QPointF(cx + radius * math.cos(angle), cy - radius * math.sin(angle))
            p.setPen(Qt.NoPen)
            p.setBrush(light)
            p.drawEllipse(tip, thick / 2, thick / 2)
            p.setBrush(QColor("#ffffff"))
            knob = thick * (0.2 + 0.06 * self.breath)
            p.drawEllipse(tip, knob, knob)
        timer_text(p, cx, cy - 6, self.main, c.text, max(28, int(size / 4.4)))
        if self.sub:
            text(p, cx, cy + size * 0.17, self.sub, c.muted, 15)
