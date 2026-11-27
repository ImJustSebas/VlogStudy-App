import tkinter as tk

from ..theme import px
from ..widgets import Lbl, ScrollFrame


class BaseView(tk.Frame):
    MAX_WIDTH = 1000

    def __init__(self, parent, app):
        super().__init__(parent, bg=app.theme.bg)
        self.app, self.t = app, app.theme

    def make_page(self, parent=None, top=None):
        t = self.t
        self.scroll = ScrollFrame(parent or self, t)
        self.scroll.pack(fill="both", expand=True)
        page = tk.Frame(self.scroll.inner, bg=t.bg)
        page.pack(fill="x", padx=px(26), pady=(px(top if top is not None else 22), px(30)))

        def center(e):
            side = max(px(22), (e.width - px(self.MAX_WIDTH)) // 2)
            page.pack_configure(padx=side)

        self.scroll.canvas.bind("<Configure>", lambda e: (
            self.scroll.canvas.itemconfigure(self.scroll.win, width=e.width), center(e)))
        return page

    def heading(self, parent, text, sub=None):
        row = tk.Frame(parent, bg=self.t.bg)
        row.pack(fill="x", pady=(0, px(18)))
        Lbl(row, self.t, text, 21, "bold", anchor="w").pack(side="left")
        if sub:
            Lbl(row, self.t, sub, 10, color=self.t.muted).pack(side="right", anchor="s")
        return row

    def on_show(self):
        pass

    def on_resize(self):
        pass

    def refresh_live(self):
        pass
