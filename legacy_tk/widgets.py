import calendar
import datetime as dt
import math
import tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk

from .theme import blend, px
from .util import DIAS_INICIAL, MESES

_fonts = {}


def measure(font):
    f = _fonts.get(font)
    if f is None:
        f = _fonts[font] = tkfont.Font(font=font)
    return f


def round_rect(c, x0, y0, x1, y1, r, **kw):
    r = max(0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
           x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(pts, smooth=True, **kw)


def gradient_round(c, x0, y0, x1, y1, r, top, bottom):
    h = int(y1 - y0)
    for i in range(h):
        d = min(i, h - 1 - i)
        inset = r - math.sqrt(max(0.0, r * r - (r - d) ** 2)) if d < r else 0
        col = blend(top, bottom, i / max(1, h - 1))
        c.create_line(x0 + inset, y0 + i + 0.5, x1 - inset + 1, y0 + i + 0.5, fill=col)


def Lbl(master, t, text="", size=10, weight="normal", color=None, bg=None, **kw):
    return tk.Label(master, text=text, font=t.font(size, weight), fg=color or t.text,
                    bg=bg or master.cget("bg"), **kw)


class WrapLabel(tk.Label):
    def __init__(self, master, t, text="", size=10, weight="normal", color=None, bg=None, **kw):
        kw.setdefault("justify", "left")
        kw.setdefault("anchor", "w")
        kw.setdefault("wraplength", px(200))
        super().__init__(master, text=text, font=t.font(size, weight), fg=color or t.text,
                         bg=bg or master.cget("bg"), **kw)
        self.bind("<Configure>", lambda e: self.configure(wraplength=max(50, e.width - 2)))


class Btn(tk.Canvas):
    def __init__(self, master, t, text="", command=None, kind="primary", size=10, weight="bold",
                 padx=16, pady=8, radius=10, shadow=False, min_chars=0, anchor="center", **kw):
        self.t, self.kind, self.command, self.disabled = t, kind, command, False
        self.text, self.shadow, self.anchor_mode = text, shadow, anchor
        self.padx, self.pady, self.radius = px(padx), px(pady), px(radius)
        self._font = t.font(size, weight)
        self._min_chars = min_chars
        self._over = False
        self._parent_bg = master.cget("bg")
        w, h = self._natural()
        super().__init__(master, width=w, height=h, bg=self._parent_bg, highlightthickness=0, bd=0,
                         cursor="hand2", **kw)
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonRelease-1>", self._click)

    def _natural(self):
        f = measure(self._font)
        w = max(f.measure(self.text), f.measure("0") * self._min_chars) + 2 * self.padx
        h = f.metrics("linespace") + 2 * self.pady + (px(4) if self.shadow else 0)
        return w, h

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self.text = kw.pop("text")
            w, h = self._natural()
            kw["width"], kw["height"] = w, h
        if cnf or kw:
            super().configure(cnf, **kw)
        self._draw()

    config = configure

    def _colors(self):
        t, k = self.t, self.kind
        if self.disabled:
            return t.surface2, t.muted
        if k == "primary":
            return (t.accent_hover if self._over else t.accent), t.accent_fg
        if k == "soft":
            return (blend(t.accent_soft, t.accent, 0.22) if self._over else t.accent_soft), t.accent
        if k == "danger":
            return t.tint(t.danger, 0.30 if self._over else 0.16), t.danger
        if k == "plain":
            return None, (t.text if self._over else t.muted)
        return (t.border if self._over else t.surface2), t.text

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4 or h < 4:
            return
        t = self.t
        fill, fg = self._colors()
        body_h = h - (px(4) if self.shadow else 0)
        if self.shadow and not self.disabled:
            round_rect(self, 1, px(4), w - 1, h - 1, self.radius, fill=blend(self._parent_bg, t.accent, 0.30),
                       outline="")
        if fill is not None:
            if self.kind == "primary" and not self.disabled:
                top = blend(fill, "#ffffff", 0.13)
                bot = blend(fill, "#000000", 0.10)
                gradient_round(self, 0, 0, w, body_h, self.radius, top, bot)
            else:
                round_rect(self, 0, 0, w - 1, body_h - 1, self.radius, fill=fill, outline="")
        if self.anchor_mode == "w":
            self.create_text(self.padx, body_h / 2, text=self.text, fill=fg, font=self._font, anchor="w")
        else:
            self.create_text(w / 2, body_h / 2, text=self.text, fill=fg, font=self._font)

    def _hover(self, over):
        if self.disabled:
            return
        self._over = over
        self._draw()

    def _click(self, e):
        if self.disabled or not (0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height()):
            return
        if self.command:
            self.command()

    def set_disabled(self, flag):
        self.disabled = flag
        self._over = False
        super().configure(cursor="arrow" if flag else "hand2")
        self._draw()


class Pill(tk.Canvas):
    def __init__(self, master, t, text="", kind="soft", size=9, weight="bold", padx=12, pady=5):
        self.t, self.text, self.kind = t, text, kind
        self._font = t.font(size, weight)
        self.padx, self.pady = px(padx), px(pady)
        w, h = self._natural()
        super().__init__(master, width=w, height=h, bg=master.cget("bg"), highlightthickness=0, bd=0)
        self.bind("<Configure>", lambda e: self._draw())

    def _natural(self):
        f = measure(self._font)
        return f.measure(self.text) + 2 * self.padx, f.metrics("linespace") + 2 * self.pady

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self.text = kw.pop("text")
            kw["width"], kw["height"] = self._natural()
        if cnf or kw:
            super().configure(cnf, **kw)
        self._draw()

    config = configure

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4:
            return
        t = self.t
        bg, fg = {"soft": (t.accent_soft, t.accent), "success": (t.tint(t.success, 0.18), t.success),
                  "muted": (t.surface2, t.muted)}[self.kind]
        round_rect(self, 0, 0, w - 1, h - 1, h / 2, fill=bg, outline="")
        self.create_text(w / 2, h / 2, text=self.text, fill=fg, font=self._font)


class Dot(tk.Canvas):
    def __init__(self, master, t, color, size=22, selected=False, command=None):
        self.t, self.color, self.selected, self.command = t, color, selected, command
        self.size = px(size)
        super().__init__(master, width=self.size, height=self.size, bg=master.cget("bg"), highlightthickness=0,
                         bd=0, cursor="hand2" if command else "")
        self.bind("<Configure>", lambda e: self._draw())
        if command:
            self.bind("<Button-1>", lambda e: command())

    def set_color(self, color):
        self.color = color
        self._draw()

    def _draw(self):
        self.delete("all")
        s = self.size
        g = px(2)
        if self.selected:
            self.create_oval(g, g, s - g, s - g, outline=self.t.text, width=px(2))
            inner = px(6)
            self.create_oval(inner, inner, s - inner, s - inner, fill=self.color, outline="")
        else:
            soft = blend(self.color, self.t.surface, 0.35)
            self.create_oval(g, g, s - g, s - g, fill=self.color, outline=soft, width=1)


class Check(tk.Canvas):
    def __init__(self, master, t, checked=False, command=None, size=26):
        self.t, self.checked, self.command = t, checked, command
        s = px(size)
        super().__init__(master, width=s, height=s, bg=master.cget("bg"), highlightthickness=0, bd=0,
                         cursor="hand2")
        self.s = s
        self.bind("<Configure>", lambda e: self._draw())
        self.bind("<Button-1>", lambda e: command and command(not self.checked))

    def _draw(self):
        self.delete("all")
        s, t = self.s, self.t
        if self.checked:
            round_rect(self, 1, 1, s - 1, s - 1, px(8), fill=t.success, outline="")
            self.create_text(s / 2, s / 2, text="✔", fill="#ffffff", font=t.font(10, "bold"))
        else:
            round_rect(self, 1, 1, s - 1, s - 1, px(8), fill=t.surface2, outline=t.border)


class Card(tk.Canvas):
    def __init__(self, master, t, pad=20, radius=16, fill=None, outline=True, **kw):
        super().__init__(master, width=1, height=px(40), bg=master.cget("bg"), highlightthickness=0, bd=0, **kw)
        self.t, self.pad, self.radius = t, px(pad), px(radius)
        self.fill = fill or t.surface
        self.has_outline = outline
        self.inner = tk.Frame(self, bg=self.fill)
        self.win = self.create_window(self.pad, self.pad, window=self.inner, anchor="nw")
        self.bind("<Configure>", self._on_conf)
        self.inner.bind("<Configure>", self._on_inner)

    def _on_conf(self, e):
        self.itemconfigure(self.win, width=max(1, e.width - 2 * self.pad))
        self.delete("bg")
        edge = blend(self.fill, self.t.border, 0.75) if self.has_outline else ""
        round_rect(self, 0, 0, e.width - 1, e.height - 1, self.radius, fill=self.fill, outline=edge, tags="bg")
        self.tag_lower("bg")

    def _on_inner(self, e):
        h = self.inner.winfo_reqheight() + 2 * self.pad
        if int(float(self.cget("height"))) != h:
            self.configure(height=h)

    def title(self, text, sub=None):
        row = tk.Frame(self.inner, bg=self.fill)
        row.pack(fill="x", pady=(0, px(12)))
        Lbl(row, self.t, text, 11, "bold").pack(side="left")
        if sub:
            Lbl(row, self.t, sub, 9, color=self.t.muted).pack(side="right")
        return row


class ProgressBar(tk.Canvas):
    def __init__(self, master, t, value=0.0, color=None, height=8, bg=None):
        super().__init__(master, height=px(height), bg=bg or master.cget("bg"), highlightthickness=0, bd=0)
        self.t, self.value, self.color = t, value, color or t.accent
        self.bind("<Configure>", lambda e: self._draw())

    def set(self, value, color=None):
        self.value = max(0.0, min(1.0, value))
        if color:
            self.color = color
        self._draw()

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 4:
            return
        round_rect(self, 0, 0, w - 1, h - 1, h / 2, fill=blend(self.cget("bg"), self.t.surface2, 0.9), outline="")
        if self.value > 0:
            round_rect(self, 0, 0, max(h, (w - 1) * self.value), h - 1, h / 2, fill=self.color, outline="")


class StatCard(Card):
    def __init__(self, master, t, title, value="", sub="", delta="", delta_good=None, pad=18):
        super().__init__(master, t, pad=pad)
        self.title_l = Lbl(self.inner, t, title, 9, color=t.muted, anchor="w")
        self.title_l.pack(fill="x")
        row = tk.Frame(self.inner, bg=t.surface)
        row.pack(fill="x", pady=(px(4), 0))
        self.value_l = Lbl(row, t, value, 19, "bold", anchor="w")
        self.value_l.pack(side="left")
        self.delta_l = Lbl(row, t, "", 9, "bold")
        self.delta_l.pack(side="left", padx=(px(8), 0), pady=(px(6), 0))
        self.sub_l = WrapLabel(self.inner, t, sub, 9, color=t.muted)
        self.sub_l.pack(fill="x", pady=(px(3), 0))
        self.set(value, sub, delta, delta_good)

    def set(self, value=None, sub=None, delta="", delta_good=None):
        t = self.t
        if value is not None:
            self.value_l.configure(text=value)
        if sub is not None:
            self.sub_l.configure(text=sub)
        color = t.muted if delta_good is None else (t.success if delta_good else t.danger)
        self.delta_l.configure(text=delta or "", fg=color)


class Field(tk.Canvas):
    def __init__(self, master, t, value="", width=22, on_enter=None, justify="left", size=10):
        self.t = t
        super().__init__(master, width=px(10), height=px(10), bg=master.cget("bg"), highlightthickness=0, bd=0)
        self.e = tk.Entry(self, relief="flat", bd=0, bg=t.surface2, fg=t.text, insertbackground=t.text,
                          font=t.font(size), width=width, justify=justify, highlightthickness=0,
                          selectbackground=t.accent, selectforeground=t.accent_fg)
        self.e.insert(0, value)
        self.padx = px(12)
        super().configure(width=self.e.winfo_reqwidth() + 2 * self.padx,
                          height=self.e.winfo_reqheight() + 2 * px(9))
        self.win = self.create_window(self.padx, 0, window=self.e, anchor="w")
        self._focus = False
        self.bind("<Configure>", self._on_conf)
        self.e.bind("<FocusIn>", lambda e: self._set_focus(True))
        self.e.bind("<FocusOut>", lambda e: self._set_focus(False))
        if on_enter:
            self.e.bind("<Return>", lambda e: on_enter())

    def _set_focus(self, v):
        self._focus = v
        self._on_conf()

    def _on_conf(self, e=None):
        w, h = self.winfo_width(), self.winfo_height()
        if w < 8:
            return
        self.delete("bg")
        t = self.t
        round_rect(self, 0, 0, w - 1, h - 1, px(10), fill=t.surface2,
                   outline=t.accent if self._focus else blend(t.surface2, t.border, 0.8), tags="bg")
        self.tag_lower("bg")
        self.coords(self.win, self.padx, h / 2)
        self.itemconfigure(self.win, width=max(1, w - 2 * self.padx))

    def get(self):
        return self.e.get().strip()

    def set(self, text):
        self.e.delete(0, "end")
        self.e.insert(0, text)

    def focus(self):
        self.e.focus_set()


class Spin(tk.Canvas):
    def __init__(self, master, t, value, lo, hi, step=1, width=4, command=None):
        self.t, self.lo, self.hi, self.step, self.command = t, lo, hi, step, command
        self._val = value
        super().__init__(master, width=px(10), height=px(10), bg=master.cget("bg"), highlightthickness=0, bd=0)
        self.e = tk.Entry(self, relief="flat", bd=0, bg=t.surface2, fg=t.text, insertbackground=t.text,
                          font=t.font(11, "bold"), width=max(2, min(width, 4)), justify="center",
                          highlightthickness=0, selectbackground=t.accent, selectforeground=t.accent_fg)
        self.e.insert(0, str(value))
        self.h = self.e.winfo_reqheight() + 2 * px(7)
        self.w = self.e.winfo_reqwidth() + 2 * self.h
        super().configure(width=self.w, height=self.h)
        self.win = self.create_window(self.w / 2, self.h / 2, window=self.e, anchor="center")
        self.bind("<Configure>", lambda e: self._draw())
        self.e.bind("<Return>", lambda e: self.commit())
        self.e.bind("<FocusOut>", lambda e: self.commit())
        self.bind("<Button-1>", self._click)

    def _draw(self):
        self.delete("bg")
        w, h, t = self.winfo_width(), self.winfo_height(), self.t
        if w < 8:
            return
        round_rect(self, 0, 0, w - 1, h - 1, h / 2, fill=t.surface2, outline="", tags="bg")
        for cx, ch in ((h / 2, "−"), (w - h / 2, "+")):
            self.create_oval(cx - h * 0.3, h / 2 - h * 0.3, cx + h * 0.3, h / 2 + h * 0.3,
                             fill=blend(t.surface2, t.text, 0.08), outline="", tags="bg")
            self.create_text(cx, h / 2 - 1, text=ch, fill=t.muted, font=t.font(12, "bold"), tags="bg")
        self.tag_lower("bg")
        self.coords(self.win, w / 2, h / 2)

    def _click(self, e):
        w, h = self.winfo_width(), self.winfo_height()
        if e.x < h:
            self.bump(-self.step)
        elif e.x > w - h:
            self.bump(self.step)

    def get(self):
        return self._val

    def commit(self):
        try:
            v = int(float(self.e.get().strip().replace(",", ".")))
        except ValueError:
            v = self._val
        self.set(v, notify=True)

    def set(self, v, notify=False):
        v = max(self.lo, min(self.hi, int(v)))
        changed = v != self._val
        self._val = v
        self.e.delete(0, "end")
        self.e.insert(0, str(v))
        if notify and changed and self.command:
            self.command(v)

    def bump(self, d):
        self.commit()
        self.set(self._val + d, notify=True)


class Toggle(tk.Canvas):
    def __init__(self, master, t, value=False, command=None):
        self.t, self.value, self.command = t, bool(value), command
        super().__init__(master, width=px(44), height=px(24), bg=master.cget("bg"),
                         highlightthickness=0, cursor="hand2")
        self.bind("<Button-1>", self._toggle)
        self._draw()

    def _toggle(self, _e=None):
        self.value = not self.value
        self._draw()
        if self.command:
            self.command(self.value)

    def set(self, v):
        self.value = bool(v)
        self._draw()

    def get(self):
        return self.value

    def _draw(self):
        self.delete("all")
        w, h = px(44), px(24)
        col = self.t.accent if self.value else self.t.surface2
        round_rect(self, 0, 0, w - 1, h - 1, h / 2, fill=col, outline="")
        pad = px(3)
        x = w - h + pad if self.value else pad
        knob = self.t.accent_fg if self.value else self.t.muted
        self.create_oval(x, pad, x + h - 2 * pad, h - pad, fill=knob, outline="")


class Segmented(tk.Canvas):
    def __init__(self, master, t, options, value, command=None, size=10):
        self.t, self.options, self.command, self.value = t, options, command, value
        self._font = t.font(size, "bold")
        f = measure(self._font)
        self.inset = px(3)
        self.widths = [f.measure(label) + 2 * px(15) for _, label in options]
        self.h = f.metrics("linespace") + 2 * px(7) + 2 * self.inset
        self.w = sum(self.widths) + 2 * self.inset
        super().__init__(master, width=self.w, height=self.h, bg=master.cget("bg"), highlightthickness=0, bd=0,
                         cursor="hand2")
        self.bind("<Button-1>", self._click)
        self._draw()

    def _draw(self):
        self.delete("all")
        t = self.t
        round_rect(self, 0, 0, self.w - 1, self.h - 1, px(12), fill=t.surface2, outline="")
        x = self.inset
        for (val, label), wd in zip(self.options, self.widths):
            on = val == self.value
            if on:
                round_rect(self, x, self.inset, x + wd - 1, self.h - self.inset - 1, px(9), fill=t.accent, outline="")
            self.create_text(x + wd / 2, self.h / 2, text=label, font=self._font,
                             fill=t.accent_fg if on else t.muted)
            x += wd

    def _click(self, e):
        x = self.inset
        for (val, _), wd in zip(self.options, self.widths):
            if x <= e.x < x + wd:
                self.select(val)
                return
            x += wd

    def select(self, v):
        changed = v != self.value
        self.value = v
        self._draw()
        if changed and self.command:
            self.command(v)

    def get(self):
        return self.value


class Select(Btn):
    def __init__(self, master, t, options, value=None, command=None, width=16):
        self.options, self.value, self.on_change = list(options), value, command
        super().__init__(master, t, "", self._open, "ghost", size=10, weight="normal", padx=14, pady=8,
                         radius=10, min_chars=width, anchor="w")
        self._refresh()

    def _label(self):
        for v, lab in self.options:
            if v == self.value:
                return lab
        return "—"

    def _refresh(self):
        self.configure(text=f"{self._label()}   ▾")

    def set_options(self, options, value=None):
        self.options = list(options)
        if value is not None or not any(v == self.value for v, _ in self.options):
            self.value = value if value is not None else (self.options[0][0] if self.options else None)
        self._refresh()

    def set(self, v):
        self.value = v
        self._refresh()

    def get(self):
        return self.value

    def _open(self):
        t = self.t
        m = tk.Menu(self, tearoff=0, bg=t.surface, fg=t.text, activebackground=t.accent,
                    activeforeground=t.accent_fg, bd=0, font=t.font(10), relief="flat")
        for v, lab in self.options:
            m.add_command(label=lab, command=lambda v=v: self._pick(v))
        try:
            m.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())
        finally:
            m.grab_release()

    def _pick(self, v):
        changed = v != self.value
        self.value = v
        self._refresh()
        if changed and self.on_change:
            self.on_change(v)


class FlowGrid(tk.Frame):
    def __init__(self, master, min_col=220, gap=14, max_cols=6, bg=None):
        super().__init__(master, bg=bg or master.cget("bg"))
        self.min_col, self.gap, self.max_cols = px(min_col), px(gap), max_cols
        self.items, self._cols = [], 0
        self.bind("<Configure>", self._on_conf)

    def add(self, w, span=1):
        self.items.append((w, span))
        if self._cols:
            self._layout(self._cols, force=True)
        return w

    def _on_conf(self, e):
        cols = max(1, min(self.max_cols, (e.width + self.gap) // (self.min_col + self.gap)))
        if cols != self._cols:
            self._layout(cols)

    def _layout(self, cols, force=False):
        old = self._cols
        self._cols = cols
        for i in range(max(old, cols)):
            self.columnconfigure(i, weight=1 if i < cols else 0, uniform="c" if i < cols else "")
        col = row = 0
        rows = []
        for w, span in self.items:
            span = min(span, cols)
            if col + span > cols:
                col, row = 0, row + 1
            rows.append((w, row, col, span))
            col += span
            if col >= cols:
                col, row = 0, row + 1
        last_row = max((r for _, r, _, _ in rows), default=0)
        tail = [i for i, x in enumerate(rows) if x[1] == last_row]
        if tail:
            used = sum(rows[i][3] for i in tail)
            i = tail[-1]
            w, r, c, span = rows[i]
            rows[i] = (w, r, c, span + cols - used)
        for w, r, c, span in rows:
            w.grid(row=r, column=c, columnspan=span, sticky="nsew",
                   padx=(0 if c == 0 else self.gap // 2, 0 if c + span >= cols else self.gap // 2),
                   pady=(0 if r == 0 else self.gap // 2, 0 if r == last_row else self.gap // 2))


class WrapRow(tk.Frame):
    def __init__(self, master, gap=8, bg=None):
        super().__init__(master, bg=bg or master.cget("bg"))
        self.gap, self.items, self._sig = px(gap), [], None
        self.bind("<Configure>", lambda e: self.relayout())

    def add(self, w, side="left"):
        self.items.append((w, side))
        w.bind("<Configure>", lambda e: self.after_idle(self.relayout), add="+")
        self.after_idle(self.relayout)
        return w

    def relayout(self):
        width = self.winfo_width()
        sig = (width, tuple(w.winfo_reqwidth() for w, _ in self.items))
        if width < 20 or sig == self._sig:
            return
        self._sig = sig
        x = row = col = 0
        for w, side in self.items:
            rw = w.winfo_reqwidth()
            if col and x + rw > width:
                row, col, x = row + 1, 0, 0
            w.grid(row=row, column=col, sticky="w", padx=(0, self.gap), pady=(0, self.gap))
            x += rw + self.gap
            col += 1


class ScrollFrame(tk.Frame):
    def __init__(self, master, t):
        super().__init__(master, bg=t.bg)
        self.canvas = tk.Canvas(self, bg=t.bg, highlightthickness=0, bd=0, yscrollincrement=px(24))
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = tk.Frame(self.canvas, bg=t.bg)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))

    def scroll(self, delta):
        if self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(int(-delta / 120 * 2) or (-1 if delta > 0 else 1), "units")

    def yview(self):
        return self.canvas.yview()[0]

    def yset(self, frac):
        self.canvas.yview_moveto(frac)


def install_wheel(root):
    def on_wheel(e):
        try:
            w = root.winfo_containing(e.x_root, e.y_root)
        except (tk.TclError, KeyError):
            return
        while w is not None:
            if isinstance(w, ScrollFrame):
                w.scroll(e.delta)
                return
            w = getattr(w, "master", None)

    root.bind_all("<MouseWheel>", on_wheel)


def apply_ttk(root, t):
    st = ttk.Style(root)
    st.theme_use("clam")
    st.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
        ("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})]})])
    st.configure("Vertical.TScrollbar", background=t.surface2, troughcolor=t.bg, bordercolor=t.bg,
                 lightcolor=t.surface2, darkcolor=t.surface2, relief="flat", width=px(8), gripcount=0)
    st.map("Vertical.TScrollbar", background=[("active", t.muted), ("pressed", t.muted)])


class Dialog(tk.Toplevel):
    def __init__(self, app, title, min_width=380):
        super().__init__(app.root)
        self.app, self.t, self.result = app, app.theme, None
        self.withdraw()
        self.title(title)
        self.configure(bg=self.t.bg)
        self.transient(app.root)
        self.resizable(False, False)
        self.body = tk.Frame(self, bg=self.t.surface, highlightthickness=1,
                             highlightbackground=blend(self.t.surface, self.t.border, 0.8))
        self.body.pack(fill="both", expand=True, padx=px(6), pady=px(6))
        self.content = tk.Frame(self.body, bg=self.t.surface)
        self.content.pack(fill="both", expand=True, padx=px(24), pady=px(22))
        tk.Frame(self.content, width=px(min_width), height=1, bg=self.t.surface).pack()
        self.bind("<Escape>", lambda e: self.close())
        self.protocol("WM_DELETE_WINDOW", self.close)

    def close(self, result=None):
        if result is not None:
            self.result = result
        try:
            self.grab_release()
        except tk.TclError:
            pass
        self.destroy()

    def show(self):
        self.update_idletasks()
        r = self.app.root
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        x = r.winfo_rootx() + (r.winfo_width() - w) // 2
        y = r.winfo_rooty() + (r.winfo_height() - h) // 3
        self.geometry(f"+{max(0, x)}+{max(0, y)}")
        self.deiconify()
        try:
            self.wait_visibility()
            self.grab_set()
        except tk.TclError:
            pass
        self.focus_set()
        self.wait_window(self)
        return self.result

    def buttons(self, specs):
        row = tk.Frame(self.content, bg=self.t.surface)
        row.pack(fill="x", pady=(px(18), 0))
        for text, value, kind in reversed(specs):
            Btn(row, self.t, text, lambda v=value: self.close(v), kind).pack(side="right", padx=(px(8), 0))
        return row


def choice(app, title, message, options):
    d = Dialog(app, title)
    Lbl(d.content, d.t, title, 13, "bold", anchor="w").pack(fill="x")
    Lbl(d.content, d.t, message, 10, color=d.t.muted, anchor="w", justify="left",
        wraplength=px(380)).pack(fill="x", pady=(px(8), 0))
    d.buttons(options)
    return d.show()


def confirm(app, title, message, ok="Aceptar", danger=False):
    return bool(choice(app, title, message, [("Cancelar", False, "ghost"),
                                             (ok, True, "danger" if danger else "primary")]))


def info(app, title, message):
    choice(app, title, message, [("Entendido", True, "primary")])


def ask_text(app, title, label, value="", ok="Guardar"):
    d = Dialog(app, title)
    Lbl(d.content, d.t, title, 13, "bold", anchor="w").pack(fill="x")
    Lbl(d.content, d.t, label, 10, color=d.t.muted, anchor="w").pack(fill="x", pady=(px(6), px(6)))
    f = Field(d.content, d.t, value, width=32, on_enter=lambda: d.close(f.get() or None))
    f.pack(fill="x")
    d.buttons([("Cancelar", None, "ghost"), (ok, "__ok__", "primary")])
    f.focus()
    d.after(50, lambda: f.e.select_range(0, "end"))
    original_close = d.close

    def close(result=None):
        original_close(f.get() or None if result == "__ok__" else None)

    d.close = close
    d.protocol("WM_DELETE_WINDOW", close)
    return d.show()


def pick_date(app, initial, marks=None, week_start=0):
    t = app.theme
    marks = marks or set()
    d = Dialog(app, "Elegir fecha")
    state = {"y": initial.year, "m": initial.month}
    head = tk.Frame(d.content, bg=t.surface)
    head.pack(fill="x")
    title_l = Lbl(head, t, "", 12, "bold")
    grid = tk.Frame(d.content, bg=t.surface)
    grid.pack(pady=(px(10), 0))

    def move(n):
        m = state["m"] - 1 + n
        state["y"] += m // 12
        state["m"] = m % 12 + 1
        draw()

    Btn(head, t, "◀", lambda: move(-1), "ghost", padx=10, pady=4).pack(side="left")
    Btn(head, t, "▶", lambda: move(1), "ghost", padx=10, pady=4).pack(side="right")
    title_l.pack(side="left", expand=True)

    def draw():
        for w in grid.winfo_children():
            w.destroy()
        title_l.configure(text=f"{MESES[state['m'] - 1].capitalize()} {state['y']}")
        for i in range(7):
            Lbl(grid, t, DIAS_INICIAL[(week_start + i) % 7], 9, "bold", color=t.muted,
                width=4).grid(row=0, column=i, pady=(0, px(4)))
        weeks = calendar.Calendar(week_start).monthdatescalendar(state["y"], state["m"])
        today = dt.date.today()
        for r, wk in enumerate(weeks, 1):
            for c, day in enumerate(wk):
                inside = day.month == state["m"]
                bg = t.surface
                fg = t.text if inside else t.border
                if day in marks and inside:
                    bg, fg = t.accent_soft, t.accent
                if day == initial:
                    bg, fg = t.accent, t.accent_fg
                lab = tk.Label(grid, text=str(day.day), width=4, bg=bg, fg=fg, cursor="hand2",
                               font=t.font(10, "bold" if day == today else "normal"), pady=px(5))
                lab.grid(row=r, column=c, padx=1, pady=1)
                lab.bind("<Button-1>", lambda e, dd=day: d.close(dd))

    draw()
    row = tk.Frame(d.content, bg=t.surface)
    row.pack(fill="x", pady=(px(12), 0))
    Btn(row, t, "Hoy", lambda: d.close(dt.date.today()), "soft", pady=6).pack(side="left")
    Btn(row, t, "Cancelar", lambda: d.close(None), "ghost", pady=6).pack(side="right")
    return d.show()
