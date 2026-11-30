import calendar
import datetime as dt
import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget
from qfluentwidgets import qconfig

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
    f = QFont("Segoe UI")
    f.setPixelSize(int(px))
    f.setBold(bold)
    return f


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


class Chart(QWidget):
    def __init__(self, height=200):
        super().__init__()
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
            self.draw(p, self.width(), self.height(), pal())

    def draw(self, p, w, h, c):
        raise NotImplementedError

    def empty(self, p, w, h, c, msg="Sin datos de estudio en este periodo"):
        text(p, w / 2, h / 2, msg, c.muted, 13)

    def mouseMoveEvent(self, e):
        pos = e.position()
        for x0, y0, x1, y1, tip in reversed(self.hits):
            if x0 <= pos.x() <= x1 and y0 <= pos.y() <= y1:
                QToolTip.showText(e.globalPosition().toPoint(), tip, self)
                return
        QToolTip.hideText()

    def leaveEvent(self, _):
        QToolTip.hideText()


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
            p.setPen(QPen(QColor(c.border if v else c.muted), 1))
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
                hh = max(2.0, ph * secs / ymax)
                col = blend(c.card, color, 0.35) if it.get("dim") else color
                segs.append((col, y_base - hh, y_base))
                y_base -= hh
            for k in range(len(segs) - 1, -1, -1):
                col, y0, y1 = segs[k]
                if k == len(segs) - 1 and y1 - y0 >= 3:
                    rr(p, cx - bw / 2, y0, cx + bw / 2, y1 + r, r, col)
                else:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(col))
                    p.drawRect(QRectF(cx - bw / 2, y0, bw, y1 - y0))
            if i % every == 0 or it.get("bold"):
                text(p, cx, h - bottom / 2 + 2, str(it["label"]), c.accent if it.get("bold") else c.muted, 10,
                     bool(it.get("bold")))
            tip = it.get("tip") or f"{it['label']}: {fmt_dur(totals[i])}"
            self.hits.append((cx - slot / 2, top, cx + slot / 2, top + ph + 20, tip))
        p.setPen(QPen(QColor(c.muted), 1))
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
        for s in sorted(sl, key=lambda s: s.start):
            a = (s.start - day0).total_seconds() / 3600
            b = (s.end - day0).total_seconds() / 3600
            col = self.colors.get(s.subject_id) or c.accent
            x0, x1 = xpos(a), max(xpos(a) + 2, xpos(b))
            rr(p, x0, y0 + 2, x1, y1 - 2, 6, col)
            self.hits.append((x0, y0, x1, y1, f"{fmt_clock(s.start, self.time_fmt)} – "
                                                f"{fmt_clock(s.end, self.time_fmt)}\n{fmt_dur(s.secs)}"))
        ys = 20
        xa, xb = xpos(fh), xpos(lh)
        p.setPen(QPen(QColor(c.muted), 2))
        p.drawLine(QPointF(xa, ys), QPointF(xb, ys))
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(c.text))
        for x in (xa, xb):
            p.drawEllipse(QPointF(x, ys), 3.5, 3.5)
        text(p, (xa + xb) / 2, ys - 11, f"{fmt_clock(first, self.time_fmt)}  →  {fmt_clock(last, self.time_fmt)}",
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
                rr(p, x, y, x + cell, y + cell, 9, fill, c.accent if day == self.today else None, 2)
                fg = readable_on(fill) if secs >= 60 else c.muted
                big = cell > 36 and secs >= 60
                text(p, x + cell / 2, y + cell / 2 - (6 if big else 0), str(day.day), fg, 11 if cell > 30 else 10, True)
                if big:
                    text(p, x + cell / 2, y + cell / 2 + 10, fmt_dur(secs), fg, 9)
                self.hits.append((x, y, x + cell, y + cell, f"{day.day}/{day.month}: {fmt_dur(secs)}"))


class Ring(QWidget):
    def __init__(self, height=300):
        super().__init__()
        self.setMinimumHeight(height)
        self.progress, self.color = 0.0, None
        self.main, self.sub = "00:00", ""
        qconfig.themeChanged.connect(self.update)
        qconfig.themeColorChanged.connect(self.update)

    def update_state(self, progress, main, sub, color):
        if (progress, main, sub, color) == (self.progress, self.main, self.sub, self.color):
            return
        self.progress, self.main, self.sub, self.color = progress, main, sub, color
        self.update()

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
        if self.progress > 0.001:
            pen.setColor(QColor(self.color or c.accent))
            p.setPen(pen)
            p.drawArc(box, 90 * 16, int(-360 * 16 * min(1.0, self.progress)))
        text(p, cx, cy - 6, self.main, c.text, max(24, int(size / 5.2)), True)
        if self.sub:
            text(p, cx, cy + size * 0.17, self.sub, c.muted, 15)
