"""Ajustes de aspecto sobre la librería de interfaz: negro puro en modo oscuro y esquinas más suaves.

El modo claro conserva sus colores.
"""
import ctypes
import re
import sys

from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication
from qfluentwidgets import SettingCard, isDarkTheme, setCustomStyleSheet
from qfluentwidgets.common import style_sheet
from qfluentwidgets.common.font import setFontFamilies

TEXT_FONT = "Segoe UI Variable Text"
DISPLAY_FONT = "Segoe UI Variable Display"
FONTS = [TEXT_FONT, "Segoe UI", "Microsoft YaHei"]

LIGHT_WINDOW = QColor(240, 244, 249)
BLACK = QColor(0, 0, 0)
CARD_RADIUS = 14
HAIRLINE = "#1f1f22"

# Grises de fondo de la librería y su equivalente sobre negro puro.
_GREYS = {23: 0, 31: 0, 32: 0, 37: 0, 39: 0, 40: 0, 43: 0, 44: 0, 45: 18, 50: 28, 51: 18, 59: 24}
_BACKGROUND = re.compile(r"(background(?:-color)?\s*:\s*)rgb\((\d+),\s*(\d+),\s*(\d+)\)")
# Sobre negro, los paneles flotantes se separan con un borde fino.
_BORDERS = {
    "dialog.qss": "#centerWidget{border:1px solid #2a2a2e}",
    "color_dialog.qss": "#centerWidget{border:1px solid #2a2a2e}",
    "menu.qss": "MenuActionListWidget{border:1px solid #2a2a2e}",
    "tool_tip.qss": "ToolTip > #container{border:1px solid #2a2a2e}",
    "info_bar.qss": 'InfoBar[type="Info"]{border:1px solid #2a2a2e}',
}
_ROUNDED = ("button.qss", "line_edit.qss", "combo_box.qss")


def _blacken(match):
    r, g, b = (int(match.group(i)) for i in (2, 3, 4))
    if r == g == b and r in _GREYS:
        v = _GREYS[r]
        return f"{match.group(1)}rgb({v}, {v}, {v})"
    return match.group(0)


def adapt_qss(path, qss):
    name = path.rsplit("/", 1)[-1]
    if name in _ROUNDED:
        qss = qss.replace("border-radius: 5px", "border-radius: 8px")
    if "/qss/dark/" in path:
        qss = _BACKGROUND.sub(_blacken, qss) + "\n" + _BORDERS.get(name, "")
    return qss


def card_colors():
    """Relleno y borde de las tarjetas."""
    if isDarkTheme():
        return BLACK, QColor(HAIRLINE)
    return QColor(255, 255, 255, 170), QColor(0, 0, 0, 14)


def paint_card(widget, radius):
    fill, border = card_colors()
    p = QPainter(widget)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(fill)
    p.setPen(border)
    p.drawRoundedRect(widget.rect().adjusted(1, 1, -1, -1), radius, radius)


def _remove_backdrop(window):
    """Quita del compositor el fondo translúcido de Windows 11 y mantiene oscuro el borde de la ventana."""
    if sys.platform != "win32" or sys.getwindowsversion().build < 22523:
        return
    dwm = ctypes.windll.dwmapi
    handle = ctypes.c_void_p(int(window.winId()))
    for attribute, value in ((38, 1), (20, 1)):  # DWMWA_SYSTEMBACKDROP_TYPE = ninguno, modo oscuro
        data = ctypes.c_int(value)
        dwm.DwmSetWindowAttribute(handle, attribute, ctypes.byref(data), ctypes.sizeof(data))


def install():
    """Debe llamarse antes de crear la ventana."""
    if getattr(style_sheet, "_studyvlog", False):
        return
    style_sheet._studyvlog = True
    original = style_sheet.getStyleSheetFromFile

    def load(file):
        path = file if isinstance(file, str) else file.fileName()
        return adapt_qss(path, original(file))

    style_sheet.getStyleSheetFromFile = load
    SettingCard.paintEvent = lambda self, _e: paint_card(self, 10)
    setFontFamilies(FONTS)


def apply_window(window):
    """Fondo de la ventana: negro puro en oscuro (sin Mica, que lo agrisa); en claro, como siempre."""
    dark = isDarkTheme()
    # El orden importa: el color se anima hacia el valor que corresponda al estado de Mica ya aplicado.
    window.setMicaEffectEnabled(not dark)
    window.setCustomBackgroundColor(LIGHT_WINDOW, BLACK)
    if dark:
        _remove_backdrop(window)
    setCustomStyleSheet(window.stackedWidget, "",
                        f"StackedWidget{{background:#000000;border:1px solid {HAIRLINE};border-right:none;"
                        "border-bottom:none;border-top-left-radius:12px}")
    fill, text, border = ("#000000", "#f5f5f7", "#2a2a2e") if dark else ("#ffffff", "#1d1d1f", "#dcdce1")
    QApplication.instance().setStyleSheet(
        f"QToolTip{{background:{fill};color:{text};border:1px solid {border};padding:6px 9px;"
        f"font-family:'{TEXT_FONT}';font-size:12px}}")
