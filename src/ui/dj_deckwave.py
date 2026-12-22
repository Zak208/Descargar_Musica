"""Ondas de la mesa DJ con el audio de verdad.

- `WaveStore`: lee cada canción en un hilo aparte y guarda la fuerza de graves, medios y agudos cada 25 ms (para la onda en
  movimiento y los vúmetros). Hilos de Python, no `QThread`: quien pregunta es el reloj de la página, así que no hacen falta señales.
- `DeckWave`: la onda de un deck. Las dos fluyen hacia el mezclador, que está en medio: en el deck de la izquierda lo que va a sonar
  viene desde la izquierda y la aguja está a la derecha; en el de la derecha, al revés. Marca compases, estribillos y la zona de mezcla.
- `MixCurve`: el dibujo del relevo que viene, en el centro del mezclador."""
import logging
import threading
from collections import OrderedDict

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from services import key_detect

logger = logging.getLogger(__name__)

RATE = 40                       # medidas por segundo
KEEP = 6                        # canciones que se guardan en memoria
MIX_COLOR = "#FFC400"


def measure(path: str):
    """(graves, medios, agudos): bytes de 0 a 255, `RATE` por segundo; None si no se puede leer."""
    np = key_detect._numpy()
    x = key_detect.decode(path) if np is not None else None
    if x is None or len(x) < 2048:
        return None
    n, sr = 512, key_detect.SAMPLE_RATE
    count = int(len(x) / sr * RATE)
    starts = np.minimum((np.arange(count) * sr / RATE).astype(int), len(x) - n)
    freqs = np.fft.rfftfreq(n, 1.0 / sr)
    window = np.hanning(n).astype(np.float32)
    bands = [(freqs >= lo) & (freqs < hi) for lo, hi in ((20, 160), (160, 2000), (2000, 5500))]
    out = np.zeros((3, count), dtype=np.float32)
    for i in range(0, count, 2048):
        frames = np.asarray(x)[starts[i:i + 2048, None] + np.arange(n)[None, :]]
        power = np.abs(np.fft.rfft(frames * window, axis=1)) ** 2
        for k, band in enumerate(bands):
            out[k, i:i + 2048] = np.sqrt(power[:, band].sum(axis=1))
    top = np.maximum(np.percentile(out, 99, axis=1, keepdims=True), 1e-6)
    return tuple(bytes(row) for row in (np.clip(out / top, 0.0, 1.0) ** 0.8 * 255).astype(np.uint8))


class WaveStore:
    """Las ondas ya medidas, por ruta. `get` no espera: devuelve None mientras se calcula."""

    def __init__(self):
        self._done, self._busy, self._lock = OrderedDict(), set(), threading.Lock()

    def get(self, path: str):
        if not path:
            return None
        with self._lock:
            if path in self._done:
                self._done.move_to_end(path)
                return self._done[path]
            if path in self._busy:
                return None
            self._busy.add(path)
        threading.Thread(target=self._work, args=(path,), name="onda-dj", daemon=True).start()
        return None

    def _work(self, path):
        try:
            found = measure(path)
        except Exception as e:
            logger.warning(f"No se pudo medir la onda de {path}: {e}")
            found = None
        with self._lock:
            self._busy.discard(path)
            self._done[path] = found
            while len(self._done) > KEEP:
                self._done.popitem(last=False)

    def level(self, path: str, seconds: float) -> float:
        """Fuerza del sonido (0 a 1) en un instante de una canción ya medida."""
        wave = self._done.get(path)
        i = int(seconds * RATE)
        if not wave or not 0 <= i < len(wave[0]):
            return 0.0
        return min(1.0, (0.5 * wave[0][i] + 0.35 * wave[1][i] + 0.15 * wave[2][i]) / 255 * 1.15)


class DeckWave(QWidget):
    """La onda en movimiento de un deck. `towards_right`: la aguja está a la derecha (deck de la izquierda)."""
    nudged = Signal(int)            # arrastre con el ratón, en milisegundos

    SECONDS = 9.0                   # lo que se ve de lo que viene
    PAST = 0.16                     # parte del ancho para lo que ya ha sonado

    def __init__(self, accent: str, towards_right: bool, parent=None):
        super().__init__(parent)
        self.accent, self.towards_right = QColor(accent), towards_right
        self._wave, self._pos, self._grid, self._chorus, self._mix, self._live = None, 0.0, None, (), None, False
        self._drag_x = None
        self.setMinimumHeight(74)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.setCursor(Qt.OpenHandCursor)
        self.setToolTip("La canción fluye hacia el mezclador. Arrastra para moverla.")

    def sizeHint(self):
        return QSize(280, 92)

    def setState(self, wave, seconds: float, grid=None, chorus=(), mix=None, live=False):
        """`mix`: (inicio, fin) de la mezcla en segundos de esta canción, o None. `live`: está sonando."""
        self._wave, self._pos, self._grid, self._chorus, self._mix, self._live = wave, seconds, grid, chorus or (), mix, live
        self.update()

    # ---- ratón
    def mousePressEvent(self, event):
        self._drag_x = event.position().x()
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self._drag_x is None or self.width() <= 0:
            return
        dx, self._drag_x = event.position().x() - self._drag_x, event.position().x()
        seconds = dx * self.SECONDS / (self.width() * (1 - self.PAST))
        self.nudged.emit(int((seconds if self.towards_right else -seconds) * 1000))

    def mouseReleaseEvent(self, _event):
        self._drag_x = None
        self.setCursor(Qt.OpenHandCursor)

    # ---- dibujo
    def _x(self, t: float) -> float:
        w = self.width()
        off = (t - self._pos) * w * (1 - self.PAST) / self.SECONDS
        return w * (1 - self.PAST) - off if self.towards_right else w * self.PAST + off

    def paintEvent(self, _event):
        p = QPainter(self)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#07080C"))
        needle = self._x(self._pos)
        first, last = self._pos - self.SECONDS * self.PAST / (1 - self.PAST), self._pos + self.SECONDS

        def span(t0, t1):
            a, b = sorted((self._x(t0), self._x(t1)))
            return max(0.0, a), min(float(w), b)

        p.setFont(QFont("Segoe UI", 7, QFont.Bold))
        for t0, t1 in self._chorus:
            if t1 > first and t0 < last:
                a, b = span(t0, t1)
                tint = QColor(self.accent)
                tint.setAlpha(34)
                p.fillRect(QRectF(a, 0, b - a, h), tint)
                p.fillRect(QRectF(a, 0, b - a, 3), self.accent)
                if b - a > 64:
                    p.setPen(self.accent)
                    p.drawText(QRectF(a + 6, 5, b - a - 12, 12), Qt.AlignLeft | Qt.AlignVCenter, "ESTRIBILLO")
        if self._mix and self._mix[1] > first and self._mix[0] < last:
            a, b = span(*self._mix)
            tint = QColor(MIX_COLOR)
            tint.setAlpha(40)
            p.fillRect(QRectF(a, 0, b - a, h), tint)
            p.fillRect(QRectF(a, h - 3, b - a, 3), QColor(MIX_COLOR))
            if b - a > 44:
                p.setPen(QColor(MIX_COLOR))
                p.drawText(QRectF(a + 6, h - 17, b - a - 12, 12), Qt.AlignLeft | Qt.AlignVCenter, "MEZCLA")
        if self._grid is not None:
            for k in range(int(self._grid.bar_at(max(0.0, first))), int(self._grid.bar_at(last)) + 1):
                x = self._x(self._grid.bar_time(k))
                p.setPen(QPen(QColor(255, 255, 255, 70 if k % 4 == 0 else 28), 1))
                p.drawLine(int(x), 0, int(x), h)

        mid = h / 2.0
        if self._wave:
            low, middle, high = self._wave
            pps = w * (1 - self.PAST) / self.SECONDS
            step = max(1, round(3.0 / pps * RATE))                       # una barra cada 3 píxeles
            half = mid - 6
            start = max(0, int(first * RATE) // step * step)
            for i in range(start, min(len(low), int(last * RATE) + 1), step):
                x = self._x(i / RATE)
                faded = i / RATE < self._pos
                for data, scale, color in ((low, 1.0, self.accent), (middle, 0.62, self.accent.lighter(165)), (high, 0.34, QColor("#FFFFFF"))):
                    size = max(1.0, max(data[i:i + step]) / 255.0 * half * scale)
                    c = QColor(color)
                    c.setAlpha((90 if faded else 235) if self._live or not faded else 60)
                    p.fillRect(QRectF(x - 1, mid - size, 2, size * 2), c)
        else:
            p.setPen(QPen(QColor(255, 255, 255, 50), 1))
            p.drawLine(0, int(mid), w, int(mid))

        # se desvanece por el borde de fuera: la canción «llega» desde su lado
        edge = QLinearGradient(0, 0, w, 0)
        dark, clear = QColor(7, 8, 12, 235), QColor(7, 8, 12, 0)
        edge.setColorAt(0.0 if self.towards_right else 1.0, dark)
        edge.setColorAt(0.22 if self.towards_right else 0.78, clear)
        p.fillRect(0, 0, w, h, edge)
        glow = QLinearGradient(needle - 14, 0, needle + 14, 0)
        light = QColor(self.accent)
        light.setAlpha(120 if self._live else 40)
        glow.setColorAt(0.0, clear)
        glow.setColorAt(0.5, light)
        glow.setColorAt(1.0, clear)
        p.fillRect(QRectF(needle - 14, 0, 28, h), glow)
        p.fillRect(QRectF(needle - 1, 0, 2, h), QColor("#FFFFFF"))


class MixCurve(QWidget):
    """El relevo que viene, dibujado: cómo se va A, cómo entra B, dónde cambian los graves y por dónde se va."""

    AROUND = 0.35                   # lo que se ve antes y después de la mezcla, en partes de su duración

    def __init__(self, accent_a: str, accent_b: str, parent=None):
        super().__init__(parent)
        self._colors = QColor(accent_a), QColor(accent_b)
        self._plan, self._pos = None, 0.0
        self.setMinimumSize(100, 64)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setToolTip("La próxima mezcla: la canción que se va, la que entra y el cambio de graves")

    def setPlan(self, plan, seconds: float):
        """`plan`: `TransitionPlan` o None; `seconds`: por dónde va la canción que suena."""
        self._plan, self._pos = plan, seconds
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(0, 0, w, h, QColor("#07080C"))
        p.setPen(QPen(QColor(255, 255, 255, 18), 1))
        for k in range(1, 4):
            p.drawLine(0, int(h * k / 4), w, int(h * k / 4))
        p.setFont(QFont("Segoe UI", 7, QFont.Bold))
        if self._plan is None:
            p.setPen(QColor("#6F7382"))
            p.drawText(self.rect(), Qt.AlignCenter, "Sin mezcla\npreparada")
            return
        length = max(self._plan.length_s, 0.4)
        start = self._plan.a_start_s - length * self.AROUND
        scale = w / (length * (1 + 2 * self.AROUND))
        x0, x1 = (self._plan.a_start_s - start) * scale, (self._plan.a_start_s + length - start) * scale
        top, bottom = 10.0, h - 10.0
        swap = x0 + (self._plan.bass_swap_at if self._plan.length_s else length / 2) * scale
        for color, high, low, begin, end in ((self._colors[0], top, bottom, 0.0, x1), (self._colors[1], bottom, top, x0, float(w))):
            path = QPainterPath(QPointF(begin, high))
            if not self._plan.length_s:                             # corte: una calla y la otra empieza en el mismo golpe
                path = QPainterPath(QPointF(begin if color is self._colors[0] else swap, top))
                begin, end = (begin, swap) if color is self._colors[0] else (swap, end)
                path.lineTo(end, top)
            elif color is self._colors[0]:                            # A manda hasta el cambio de graves y luego se va
                path.lineTo(x0, high)
                path.cubicTo(swap, high, swap, high, x1, low)
            else:                                                   # B asoma sin graves y manda desde el cambio
                path.cubicTo(swap, high, swap, low, x1, low)
                path.lineTo(float(w), low)
            p.setPen(QPen(color, 2.2))
            p.drawPath(path)
            path.lineTo(end, bottom)
            path.lineTo(begin, bottom)
            fill = QColor(color)
            fill.setAlpha(40)
            p.fillPath(path, fill)
        p.setPen(QPen(QColor(MIX_COLOR), 1, Qt.DashLine))
        p.drawLine(QPointF(swap, 0), QPointF(swap, h))
        p.setPen(QColor(MIX_COLOR))
        left = swap > w * 0.55
        p.drawText(QRectF(swap - 54 if left else swap + 4, h / 2 - 7, 50, 14), (Qt.AlignRight if left else Qt.AlignLeft) | Qt.AlignVCenter,
                   "GRAVES" if self._plan.length_s else "CORTE")
        now = (self._pos - start) * scale
        if 0 <= now <= w:
            p.fillRect(QRectF(now - 1, 0, 2, h), QColor("#FFFFFF"))
