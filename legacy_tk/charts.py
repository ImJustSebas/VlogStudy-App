import datetime as dt
import math
import tkinter as tk

from .theme import blend, px, readable_on
from .widgets import round_rect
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


class Chart(tk.Canvas):
    def __init__(self, master, t, height=200):
        super().__init__(master, height=px(height), bg=t.surface, highlightthickness=0, bd=0)
        self.t = t
        self.hits = []
        self._tip_key = None
        self._pending = None
        self.bind("<Configure>", self._schedule)
        self.bind("<Motion>", self._motion)
        self.bind("<Leave>", lambda e: self._hide_tip())

    def _schedule(self, _e=None):
        if self._pending is None:
            self._pending = self.after_idle(self._redraw)

    def _redraw(self):
        self._pending = None
        if self.winfo_width() < 30 or self.winfo_height() < 20:
            return
        self.delete("all")
        self.hits = []
        self._tip_key = None
        self.draw(self.winfo_width(), self.winfo_height())

    def draw(self, w, h):
        raise NotImplementedError

    def set_data(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)
        self._schedule()

    def empty_message(self, w, h, text="Sin datos de estudio en este periodo"):
        self.create_text(w / 2, h / 2, text=text, fill=self.t.muted, font=self.t.font(10))

    def _motion(self, e):
        hit = None
        for i, (x0, y0, x1, y1, txt) in enumerate(self.hits):
            if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                hit = (i, txt)
        if not hit:
            self._hide_tip()
            return
        if self._tip_key != hit[0]:
            self._hide_tip()
            self._tip_key = hit[0]
            t = self.t
            txt = self.create_text(0, 0, text=hit[1], anchor="nw", fill=t.text, font=t.font(9),
                                   tags="tip", justify="left")
            x0, y0, x1, y1 = self.bbox(txt)
            pad = px(6)
            self.create_rectangle(x0 - pad, y0 - pad, x1 + pad, y1 + pad, fill=t.surface2,
                                  outline=t.border, tags="tip")
            self.tag_raise(txt)
        bx0, by0, bx1, by1 = self.bbox("tip")
        w, h = bx1 - bx0, by1 - by0
        nx = e.x + px(14)
        if nx + w > self.winfo_width() - 2:
            nx = e.x - w - px(14)
        ny = max(2, min(e.y - h - px(6), self.winfo_height() - h - 2))
        self.move("tip", nx - bx0 + px(0), ny - by0)

    def _hide_tip(self):
        self.delete("tip")
        self._tip_key = None


class BarChart(Chart):

    def __init__(self, master, t, items=None, goal=None, height=210, color=None, max_label_every=None):
        super().__init__(master, t, height)
        self.items, self.goal = items or [], goal
        self.color = color or t.accent

    def draw(self, w, h):
        t = self.t
        items = self.items
        totals = [sum(s[1] for s in it["stack"]) for it in items]
        vmax = max(totals + [self.goal or 0, 0])
        if not items or max(totals) <= 0:
            self.empty_message(w, h)
            return
        use_h = vmax >= 2.5 * 3600
        unit = 3600.0 if use_h else 60.0
        step = nice_step(vmax / unit, 4)
        top_val = math.ceil(vmax / unit / step) * step
        ymax = top_val * unit
        left, right, top, bottom = px(40), px(8), px(10), px(24)
        pw, ph = w - left - right, h - top - bottom
        if pw <= 10 or ph <= 10:
            return
        v = 0.0
        while v <= top_val + 1e-9:
            y = top + ph - ph * (v * unit / ymax)
            self.create_line(left, y, w - right, y, fill=t.border if v else t.muted, width=1)
            lab = f"{v:g} h" if use_h else f"{v:g} m"
            self.create_text(left - px(6), y, text=lab, anchor="e", fill=t.muted, font=t.font(8))
            v += step
        n = len(items)
        slot = pw / n
        bw = max(px(3), min(slot * 0.68, px(54)))
        max_len = max(len(str(it["label"])) for it in items)
        every = max(1, math.ceil((max_len * px(7) + px(6)) / slot))
        labels = []
        base = top + ph
        rr = min(px(6), bw / 2)
        for i, it in enumerate(items):
            cx = left + slot * (i + 0.5)
            y_base = base
            segs = []
            for color, secs, _name in it["stack"]:
                if secs <= 0:
                    continue
                hh = max(2.0, ph * secs / ymax)
                col = blend(t.surface, color, 0.35) if it.get("dim") else color
                segs.append((col, y_base - hh, y_base))
                y_base -= hh
            for k in range(len(segs) - 1, -1, -1):
                col, y0, y1 = segs[k]
                if k == len(segs) - 1 and y1 - y0 >= 3:
                    round_rect(self, cx - bw / 2, y0, cx + bw / 2, y1 + rr, rr, fill=col, outline="")
                else:
                    self.create_rectangle(cx - bw / 2, y0, cx + bw / 2, y1, fill=col, outline="")
            if i % every == 0 or it.get("bold"):
                labels.append((cx, it))
            tip = it.get("tip") or f"{it['label']}: {fmt_dur(totals[i])}"
            self.hits.append((cx - slot / 2, top, cx + slot / 2, top + ph + px(20), tip))
        self.create_rectangle(left, base, w - right, base + px(12), fill=t.surface, outline="")
        self.create_line(left, base, w - right, base, fill=t.muted)
        for cx, it in labels:
            self.create_text(cx, h - bottom / 2 + px(2), text=str(it["label"]), anchor="center",
                             fill=t.accent if it.get("bold") else t.muted,
                             font=t.font(8, "bold" if it.get("bold") else "normal"))
        if self.goal and self.goal <= ymax:
            y = top + ph - ph * (self.goal / ymax)
            self.create_line(left, y, w - right, y, fill=t.warn, dash=(5, 4), width=1)
            self.create_text(w - right - 2, y - px(2), text="meta", anchor="se", fill=t.warn, font=t.font(8))


class TimelineChart(Chart):

    def __init__(self, master, t, slices=None, colors=None, time_fmt="24h", height=120):
        super().__init__(master, t, height)
        self.slices, self.colors, self.time_fmt = slices or [], colors or {}, time_fmt

    def draw(self, w, h):
        t = self.t
        sl = self.slices
        if not sl:
            self.empty_message(w, h, "Sin sesiones este día")
            return
        first = min(s.start for s in sl)
        last = max(s.end for s in sl)
        day0 = dt.datetime.combine(first.date(), dt.time.min)
        fh = (first - day0).total_seconds() / 3600
        lh = (last - day0).total_seconds() / 3600
        lo = max(0, min(6, math.floor(fh)))
        hi = min(24, max(22, math.ceil(lh)))
        left, right = px(14), px(14)
        pw = w - left - right
        span = hi - lo

        def xpos(hours):
            return left + pw * (hours - lo) / span

        track_y0, track_y1 = px(34), h - px(30)
        round_rect(self, left, track_y0, left + pw, track_y1, px(8), fill=t.surface2, outline="")
        every = 1 if pw / span >= px(34) else 2 if pw / span >= px(18) else 3
        for hr in range(lo, hi + 1):
            x = xpos(hr)
            self.create_line(x, track_y0, x, track_y1, fill=t.border)
            if (hr - lo) % every == 0:
                self.create_text(x, track_y1 + px(10), text=fmt_hour_label(hr, self.time_fmt), fill=t.muted,
                                 font=t.font(8))
        for s in sorted(sl, key=lambda s: s.start):
            a = (s.start - day0).total_seconds() / 3600
            b = (s.end - day0).total_seconds() / 3600
            col = self.colors.get(s.subject_id) or t.accent
            x0, x1 = xpos(a), max(xpos(a) + 2, xpos(b))
            round_rect(self, x0, track_y0 + 2, x1, track_y1 - 2, px(6), fill=col, outline="")
            tip = (f"{fmt_clock(s.start, self.time_fmt)} – {fmt_clock(s.end, self.time_fmt)}\n"
                   f"{fmt_dur(s.secs)}")
            self.hits.append((x0, track_y0, x1, track_y1, tip))
        ys = px(18)
        xa, xb = xpos(fh), xpos(lh)
        self.create_line(xa, ys, xb, ys, fill=t.muted, width=2)
        self.create_oval(xa - 3, ys - 3, xa + 3, ys + 3, fill=t.text, outline="")
        self.create_oval(xb - 3, ys - 3, xb + 3, ys + 3, fill=t.text, outline="")
        mid = (xa + xb) / 2
        self.create_text(mid, ys - px(9), fill=t.text, font=t.font(8, "bold"),
                         text=f"{fmt_clock(first, self.time_fmt)}  →  {fmt_clock(last, self.time_fmt)}")


class MonthHeatmap(Chart):

    def __init__(self, master, t, month_first=None, totals=None, week_start=0, ref=None, today=None):
        super().__init__(master, t, 220)
        self.month_first = month_first or dt.date.today().replace(day=1)
        self.totals, self.week_start, self.ref = totals or {}, week_start, ref
        self.today = today or dt.date.today()

    def draw(self, w, h):
        import calendar
        t = self.t
        weeks = calendar.Calendar(self.week_start).monthdatescalendar(self.month_first.year,
                                                                      self.month_first.month)
        head = px(20)
        gap = px(4)
        cell = max(px(22), min(px(58), (w - gap * 6) / 7))
        need = int(head + len(weeks) * (cell + gap))
        if abs(int(self.cget("height")) - need) > 1:
            self.configure(height=need)
            return
        total_w = cell * 7 + gap * 6
        x0 = (w - total_w) / 2
        for i in range(7):
            self.create_text(x0 + i * (cell + gap) + cell / 2, head / 2,
                             text=DIAS_INICIAL[(self.week_start + i) % 7], fill=t.muted, font=t.font(8, "bold"))
        ref = self.ref or max(self.totals.values(), default=0) or 3600
        for r, wk in enumerate(weeks):
            for c, day in enumerate(wk):
                x, y = x0 + c * (cell + gap), head + r * (cell + gap)
                if day.month != self.month_first.month:
                    continue
                secs = self.totals.get(day, 0.0)
                if secs >= 60:
                    lvl = min(1.0, secs / ref)
                    fill = blend(t.surface2, t.accent, 0.25 + 0.75 * lvl)
                else:
                    fill = t.surface2
                outline = t.accent if day == self.today else ""
                round_rect(self, x, y, x + cell, y + cell, px(9), fill=fill, outline=outline,
                           width=2 if outline else 1)
                fg = readable_on(fill) if secs >= 60 else t.muted
                self.create_text(x + cell / 2, y + cell / 2 - (px(5) if cell > px(36) and secs >= 60 else 0),
                                 text=str(day.day), fill=fg, font=t.font(9 if cell > px(30) else 8, "bold"))
                if cell > px(36) and secs >= 60:
                    self.create_text(x + cell / 2, y + cell / 2 + px(9), text=fmt_dur(secs), fill=fg,
                                     font=t.font(7))
                self.hits.append((x, y, x + cell, y + cell, f"{day.day}/{day.month}: {fmt_dur(secs)}"))


class Ring(tk.Canvas):

    def __init__(self, master, t, height=300):
        super().__init__(master, height=px(height), bg=master.cget("bg"), highlightthickness=0, bd=0)
        self.t = t
        self.progress, self.color = 0.0, t.accent
        self.main, self.sub = "00:00", ""
        self.bind("<Configure>", lambda e: self._draw())

    def update_state(self, progress, main, sub, color):
        if (progress, main, sub, color) == (self.progress, self.main, self.sub, self.color):
            return
        self.progress, self.main, self.sub, self.color = progress, main, sub, color
        self._draw()

    def _draw(self):
        self.delete("all")
        t = self.t
        w, h = self.winfo_width(), self.winfo_height()
        if w < 60 or h < 60:
            return
        size = min(w, h) - px(16)
        cx, cy = w / 2, h / 2
        r = size / 2
        thick = max(px(10), int(size * 0.055))
        box = (cx - r + thick / 2, cy - r + thick / 2, cx + r - thick / 2, cy + r - thick / 2)
        self.create_arc(*box, start=0, extent=359.9, style="arc", outline=t.surface2, width=thick)
        if self.progress > 0.001:
            self.create_arc(*box, start=90, extent=-359.9 * min(1.0, self.progress), style="arc",
                            outline=self.color, width=thick)
        big = max(18, int(size / 7.5 / px(1)))
        self.create_text(cx, cy - px(6), text=self.main, fill=t.text,
                         font=t.font(big, "bold"))
        if self.sub:
            self.create_text(cx, cy + size * 0.17, text=self.sub, fill=t.muted, font=t.font(11))
