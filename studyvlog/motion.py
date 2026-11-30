"""Animaciones sincronizadas con el refresco del monitor.

Qt mueve sus animaciones con un temporizador fijo de 16 ms, que no encaja con monitores de 75, 120 o 144 Hz.
Aquí cada fotograma lo marca el compositor de Windows (DwmFlush) y el avance depende del tiempo real transcurrido.
"""
import ctypes
import sys
import threading
import time

import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent, QObject, QPoint, QRect, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QPainter, QPixmap, QRegion
from PySide6.QtWidgets import QApplication, QWidget


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def out_cubic(t):
    return 1 - (1 - t) ** 3


def out_quint(t):
    return 1 - (1 - t) ** 5


def linear(t):
    return t


class _Clock(QObject):
    """Emite un fotograma por cada refresco de pantalla, solo mientras haya algo animándose."""

    vsync = Signal()

    def __init__(self):
        super().__init__()
        self.jobs = {}
        self._last = 0.0
        self._wake = threading.Event()
        self._pending = False
        self._stopping = False
        self._thread = None
        self._timer = None
        if sys.platform == "win32":
            self.vsync.connect(self._frame, Qt.QueuedConnection)
            self._thread = threading.Thread(target=self._wait_vsync, daemon=True)
            self._thread.start()
            QCoreApplication.instance().aboutToQuit.connect(self.stop)
        else:
            self._timer = QTimer(self)
            self._timer.setTimerType(Qt.PreciseTimer)
            self._timer.timeout.connect(self._frame)

    def _wait_vsync(self):
        flush = ctypes.windll.dwmapi.DwmFlush
        while True:
            self._wake.wait()
            if self._stopping:
                return
            before = time.perf_counter()
            failed = flush() != 0
            # Sin composición (pantalla apagada, escritorio remoto) DwmFlush vuelve al instante.
            if failed or time.perf_counter() - before < 0.002:
                time.sleep(0.008)
            if self._pending or self._stopping or not self._wake.is_set():
                continue
            self._pending = True
            try:
                self.vsync.emit()
            except RuntimeError:
                return

    def stop(self):
        self._stopping = True
        self._wake.set()
        if self._thread:
            self._thread.join(0.2)

    def add(self, key, job):
        if not self.jobs:
            self._last = time.perf_counter()
        self.jobs[key] = job
        if self._timer:
            if not self._timer.isActive():
                rate = QApplication.primaryScreen().refreshRate() or 60
                self._timer.start(max(4, int(1000 / rate)))
        else:
            self._wake.set()

    @Slot()
    def _frame(self):
        self._pending = False
        now = time.perf_counter()
        step, self._last = min(0.05, now - self._last), now
        for key, job in list(self.jobs.items()):
            if self.jobs.get(key) is not job:
                continue
            try:
                keep = job(now, step)
            except Exception:
                self.jobs.pop(key, None)
                sys.excepthook(*sys.exc_info())
                continue
            if not keep and self.jobs.get(key) is job:
                del self.jobs[key]
        if not self.jobs:
            if self._timer:
                self._timer.stop()
            else:
                self._wake.clear()


_clock = None


def clock():
    global _clock
    if _clock is None or not shiboken6.isValid(_clock):
        _clock = _Clock()
    return _clock


def tween(owner, key, ms, apply, delay=0, ease=out_cubic, done=None):
    """Llama a apply(avance) con el avance de 0 a 1. Repetir (owner, key) sustituye la animación anterior."""
    start = time.perf_counter() + delay / 1000

    def job(now, _step):
        if not shiboken6.isValid(owner):
            return False
        t = clamp((now - start) / (ms / 1000))
        if now < start:
            return True
        apply(ease(t))
        if t < 1:
            return True
        if done:
            done()
        return False

    clock().add((id(owner), key), job)


def loop(owner, key, step):
    """Llama a step(segundos) en cada fotograma mientras devuelva True."""
    clock().add((id(owner), key), lambda _now, dt: shiboken6.isValid(owner) and step(dt))


def cancel(owner, key):
    if _clock is not None:
        _clock.jobs.pop((id(owner), key), None)


_quiet = False


class quiet:
    """Los widgets creados dentro aparecen ya terminados (actualizaciones que no deben volver a animarse)."""

    def __enter__(self):
        global _quiet
        self.before, _quiet = _quiet, True

    def __exit__(self, *_):
        global _quiet
        _quiet = self.before


class Reveal:
    """Mixin: el widget dibuja su entrada con self.shown_t (de 0 a 1) cada vez que se muestra."""

    REVEAL_MS = 750
    REVEAL_DELAY = 160

    def init_reveal(self):
        self.instant = _quiet
        self.shown_t = 1.0 if self.instant else 0.0

    def _reveal_step(self, t):
        self.shown_t = t
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        if self.instant:
            self.instant = False
        elif not e.spontaneous():
            self.shown_t = 0.0
            tween(self, "reveal", self.REVEAL_MS, self._reveal_step, self.REVEAL_DELAY, linear)


class _Transition(QWidget):
    """Anima una foto de la página: mucho más barato que mover todos sus widgets en cada fotograma."""

    MS, STAGGER, MAX_DELAY = 360, 38, 230

    def __init__(self, target, blocks, dx, dy, fade_base):
        super().__init__(target.parentWidget())
        self.target, self.dx, self.dy, self.fade_base = target, dx, dy, fade_base
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(target.geometry())
        ratio = target.devicePixelRatioF()
        self.shot = QPixmap(target.size() * ratio)
        self.shot.setDevicePixelRatio(ratio)
        self.shot.fill(Qt.transparent)
        QWidget.render(target, self.shot, QPoint(), QRegion(), QWidget.DrawChildren)  # las vistas tienen su propio render()
        area = target.rect()
        rects = []
        for w in blocks:
            rect = QRect(w.mapTo(target, QPoint()), w.size()).intersected(area)
            if not rect.isEmpty():
                rects.append(rect)
        rects.sort(key=lambda r: (r.y(), r.x()))
        self.blocks = [(r, min(i * self.STAGGER, self.MAX_DELAY)) for i, r in enumerate(rects)]
        self.base = QRegion(area)
        for r in rects:
            self.base -= QRegion(r)
        self.total = self.MS + (self.blocks[-1][1] if self.blocks else 0)
        self.elapsed = 0.0
        target.installEventFilter(self)

    def start(self):
        self.target.setMask(QRegion(0, 0, 1, 1))
        self.show()
        self.raise_()
        tween(self, "run", self.total, self._advance, ease=linear, done=self.finish)

    def _advance(self, t):
        self.elapsed = t * self.total
        self.update()

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.Resize, QEvent.Hide):
            self.finish()
        return False

    def finish(self):
        global _active
        if _active is not self:
            return
        _active = None
        cancel(self, "run")
        if shiboken6.isValid(self.target):
            self.target.removeEventFilter(self)
            self.target.clearMask()
        self.hide()
        self.deleteLater()

    def paintEvent(self, _):
        p = QPainter(self)
        ratio = self.shot.devicePixelRatio()
        p.save()
        p.setClipRegion(self.base)
        if self.fade_base:
            p.setOpacity(out_cubic(clamp(self.elapsed / (self.MS * 0.6))))
        p.drawPixmap(0, 0, self.shot)
        p.restore()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        for r, delay in self.blocks:
            t = clamp((self.elapsed - delay) / self.MS)
            if t <= 0:
                continue
            move = 1 - out_quint(t)
            source = QRectF(r.x() * ratio, r.y() * ratio, r.width() * ratio, r.height() * ratio)
            p.setOpacity(out_cubic(t))
            p.drawPixmap(QRectF(r).translated(self.dx * move, self.dy * move), self.shot, source)


_active = None


def busy():
    return _active is not None


def finish_transition():
    if _active is not None:
        _active.finish()


def settle(root):
    """Aplica ya los cambios pendientes de disposición y visibilidad de root y sus hijos.

    No procesa eventos de otros objetos, para que nada reconstruya la interfaz a mitad de una construcción.
    """
    widgets = [root, *root.findChildren(QWidget)]
    # Ida y vuelta: primero aparecen los hijos y después los padres recalculan su tamaño.
    for w in widgets + widgets[::-1] + widgets:
        if shiboken6.isValid(w):
            QCoreApplication.sendPostedEvents(w, 0)


def enter(target, blocks, dx=0, dy=34, fade_base=True):
    """Entrada escalonada de los bloques de una página. blocks es una función que devuelve sus widgets."""
    global _active
    finish_transition()
    window = target.window()
    if not target.isVisible() or window.isMinimized() or target.parentWidget() is None:
        return
    settle(target)
    _active = _Transition(target, blocks(), dx, dy, fade_base)
    _active.start()


class SmoothWheel(QObject):
    """Desplazamiento con inercia para la rueda del ratón, a la frecuencia del monitor."""

    NOTCH, TAU = 130.0, 0.075

    def __init__(self, area):
        super().__init__(area)
        self.bar = area.verticalScrollBar()
        self.pos = self.goal = 0.0
        self.sent = None
        self.last_wheel = 0.0
        self.streak = 0
        area.viewport().installEventFilter(self)

    def eventFilter(self, obj, e):
        if e.type() != QEvent.Wheel or e.modifiers() != Qt.NoModifier:
            return False
        angle = e.angleDelta().y()
        # Los paneles táctiles envían pasos finos y ya son fluidos: se aplican sin interpolar.
        if not angle or not e.pixelDelta().isNull() or abs(angle) % 120:
            if not angle:
                return False
            self.stop()
            delta = e.pixelDelta().y() or angle
            self.bar.setValue(self.bar.value() - delta)
            e.accept()
            return True
        value = self.bar.value()
        if (angle > 0 and value <= self.bar.minimum()) or (angle < 0 and value >= self.bar.maximum()):
            return False
        now = time.perf_counter()
        self.streak = min(8, self.streak + 1) if now - self.last_wheel < 0.12 else 0
        self.last_wheel = now
        if self.sent is None or value != self.sent:
            self.pos = self.goal = float(value)
            self.sent = value
        move = -angle / 120 * self.NOTCH * (1 + self.streak * 0.12)
        if (self.goal - self.pos) * move < 0:
            self.goal = self.pos
        self.goal = clamp(self.goal + move, self.bar.minimum(), self.bar.maximum())
        loop(self, "scroll", self._step)
        e.accept()
        return True

    def stop(self):
        cancel(self, "scroll")
        self.sent = None

    def _step(self, dt):
        if self.bar.value() != self.sent:
            # Alguien más movió la barra (arrastre, teclado, reconstrucción): se respeta.
            self.sent = None
            return False
        self.goal = clamp(self.goal, self.bar.minimum(), self.bar.maximum())
        self.pos += (self.goal - self.pos) * (1 - 2.718281828 ** (-dt / self.TAU))
        done = abs(self.goal - self.pos) < 0.6
        if done:
            self.pos = self.goal
        self.sent = int(round(self.pos))
        self.bar.setValue(self.sent)
        return not done
