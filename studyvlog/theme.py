_SCALE = 1.0


def set_scale(s):
    global _SCALE
    _SCALE = max(0.75, float(s))


def px(n):
    return int(round(n * _SCALE))


PALETTES = {
    "dark": dict(bg="#000000", side="#000000", surface="#000000", surface2="#121214", border="#1f1f22",
                 text="#e9ebf1", muted="#8e96a8", danger="#ef5b5b", success="#3ecf8e", warn="#f5b84b"),
    "light": dict(bg="#f1f3f8", side="#fafbfd", surface="#ffffff", surface2="#eef0f6", border="#e3e6ee",
                  text="#1a1d27", muted="#667086", danger="#d94646", success="#1c9f67", warn="#bf8312"),
}

ACCENTS = [("Índigo", "#6c7bff"), ("Azul", "#3b9dff"), ("Turquesa", "#1fbfb0"), ("Verde", "#4cc76e"),
           ("Naranja", "#ff9f43"), ("Rojo", "#ff5d5d"), ("Rosa", "#ff6b9d"), ("Violeta", "#a66cff")]

SUBJECT_COLORS = ["#6c7bff", "#1fbfb0", "#ff9f43", "#ff6b9d", "#4cc76e", "#a66cff",
                  "#3b9dff", "#f5c542", "#ff5d5d", "#8d99ae"]


def hex_rgb(c):
    c = c.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def rgb_hex(r, g, b):
    return "#%02x%02x%02x" % (max(0, min(255, int(round(r)))), max(0, min(255, int(round(g)))),
                              max(0, min(255, int(round(b)))))


def blend(c1, c2, t):
    a, b = hex_rgb(c1), hex_rgb(c2)
    return rgb_hex(*(a[i] + (b[i] - a[i]) * t for i in range(3)))


def luminance(c):
    r, g, b = (v / 255 for v in hex_rgb(c))
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def readable_on(bg):
    return "#ffffff" if luminance(bg) < 0.40 else "#14161c"


def valid_hex(c):
    try:
        if not isinstance(c, str) or not c.startswith("#") or len(c) not in (4, 7):
            return False
        hex_rgb(c)
        return True
    except ValueError:
        return False


class Theme:
    def __init__(self, mode, accent, font_scale=1.0, family="Segoe UI"):
        self.mode = mode
        for k, v in PALETTES[mode].items():
            setattr(self, k, v)
        self.accent = accent if valid_hex(accent) else ACCENTS[0][1]
        self.accent_fg = readable_on(self.accent)
        self.accent_soft = blend(self.surface, self.accent, 0.18)
        self.accent_hover = blend(self.accent, "#ffffff" if mode == "dark" else "#000000", 0.14)
        self.font_scale = font_scale
        self.family = family

    def font(self, size=10, weight="normal"):
        return (self.family, max(7, int(round(size * self.font_scale))), weight)

    def tint(self, color, amount=0.18):
        return blend(self.surface, color, amount)


class Pal:

    def __init__(self):
        from qfluentwidgets import isDarkTheme, themeColor
        dark = isDarkTheme()
        base = PALETTES["dark" if dark else "light"]
        self.dark = dark
        self.accent = themeColor().name()
        self.text = "#f5f5f7" if dark else "#1a1a1a"
        self.muted = "#8e8e93" if dark else "#6b6b73"
        self.track = "#1c1c1e" if dark else "#e4e4ea"
        self.border = "#2a2a2e" if dark else "#d6d6dd"
        self.grid = "#161618" if dark else "#e6e6ec"
        self.card = "#000000" if dark else "#fbfbfb"
        self.danger, self.success, self.warn = base["danger"], base["success"], base["warn"]


def pal():
    return Pal()
