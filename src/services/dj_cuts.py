"""Cortes del modo DJ: lo que hay que saber del AUDIO para cortar de una canción (A) a otra (B) de otro tempo como lo hace un DJ.

Funciones puras sobre arrays (n, 2) float32 a 44.100 Hz, sin Qt; numpy solo al usarlas. Las usa `dj_engine._cut`:

  near_hit    el golpe de verdad que hay junto a un instante de la rejilla (que se va hasta unos 40 ms): el corte se pone justo antes,
              para que A no deje asomar su golpe siguiente y B no pierda el ataque del primero.
  ends_alone  ¿A se acaba sola en el corte (final, ruptura, nota que se apaga)? Entonces no hace falta ningún efecto: se deja sonar
              su propia cola, que es lo que mejor suena.
  next_end    si A se va a callar sola en el compás siguiente, el instante en que lo hace: se corta ahí y no unos golpes antes.
  has_base    ¿B entra con bombo y bajo, o es una parte sin ritmo (voz, acorde, ambiente)?
  loud_db     volumen percibido (filtro K de la norma BS.1770), sin contar el silencio.
  jump_db     cuánto cambia el timbre en el corte: con eso se decide si un efecto ha servido de algo.
  no_louder   un efecto encima de A no puede sonar más fuerte que A sola.
  wet_gain    cuánto hay que bajar la cola de un efecto para que no tape la entrada de B."""
import math

from services import dj_dsp
from services.mix_types import SAMPLE_RATE

HIT_BACK_S, HIT_AHEAD_S = 0.045, 0.060      # hasta dónde se busca el golpe de B, antes y después de la rejilla
HIT_LEAD_S = 0.004                          # y cuánto antes de él se corta
HIT_MIN_DB = 6.0                            # subida mínima para llamarlo golpe
BODY_S = 8.0                                # lo que sonaba antes del corte: con eso se compara
ALONE_DB = 7.0                              # A «se acaba sola» si en los dos golpes siguientes queda 7 dB o más por debajo
END_DB, END_HOLD_S = 12.0, 0.8              # A «se calla» si cae 12 dB durante 0,8 s
BASE_SHARE_DB, BASE_BEATS = -10.0, 3.0       # B lleva base si en sus 3 primeros golpes los graves quedan a menos de 10 dB del total
MASK_BASE_DB, MASK_OPEN_DB = -10.0, -5.0    # nivel máximo de una cola frente a B: con base y sin base
USELESS_DB = -20.0                          # si hay que bajarla más que esto respecto a A, no se oye: mejor el corte limpio


def _db(p) -> float:
    return 10.0 * math.log10(max(float(p), 1e-12))


def _blocks(x, block):
    """Potencia media (los dos canales sumados) de cada bloque de `block` muestras."""
    np = dj_dsp._np()
    k = len(x) // block
    return np.square(x[:k * block], dtype=np.float64).sum(axis=1).reshape(k, block).mean(axis=1)


def _weighted(x):
    """x con el filtro K (en frecuencia, sin fase: solo se usa para medir)."""
    np = dj_dsp._np()
    size = dj_dsp._fast_len(len(x) + 4096)
    h = np.sqrt(dj_dsp._ear_response(np.fft.rfftfreq(size, 1.0 / SAMPLE_RATE), SAMPLE_RATE))
    return np.fft.irfft(np.fft.rfft(x.T.astype(np.float64), n=size, axis=1) * h, n=size, axis=1)[:, :len(x)].T


def loud_db(x, gate_db=-50.0):
    """Volumen percibido de x en dB, contando solo los bloques de 50 ms que suenan, o None si nada suena."""
    if len(x) < 2205:
        return None
    p = _blocks(_weighted(x), 2205)
    p = p[p > 10 ** (gate_db / 10.0)]
    return _db(p.mean()) if len(p) else None


def near_hit(data, at, back_s=HIT_BACK_S, ahead_s=HIT_AHEAD_S):
    """Muestra justo antes (`HIT_LEAD_S`) del golpe más claro entre `at - back_s` y `at + ahead_s`, o None si no hay ninguno.
    Un golpe es una subida brusca (graves o agudos) de al menos `HIT_MIN_DB` y de la mitad de los más claros de alrededor."""
    np = dj_dsp._np()
    ms = int(SAMPLE_RATE / 1000)
    lo, hi = max(0, at - SAMPLE_RATE), min(len(data), at + SAMPLE_RATE)
    if hi - lo < SAMPLE_RATE // 2:
        return None
    low, _, high = dj_dsp.split_bands(data[lo:hi])
    rise = 0.0
    for band in (low, high):
        total = np.concatenate(([0.0], np.cumsum(_blocks(band, ms))))
        i = np.arange(15, len(total) - 5)
        after, before = (total[i + 5] - total[i]) / 5.0, (total[i] - total[i - 15]) / 15.0
        floor = 0.01 * np.percentile(after, 90) + 1e-10
        rise = rise + np.maximum(0.0, 10.0 * np.log10((after + floor) / (before + floor)))
    t = lo + i * ms
    near = (t >= at - int(back_s * SAMPLE_RATE)) & (t <= at + int(ahead_s * SAMPLE_RATE))
    if not near.any():
        return None
    k = int(np.argmax(np.where(near, rise, -1.0)))
    if rise[k] < max(HIT_MIN_DB, 0.5 * float(np.percentile(rise, 98))):
        return None
    return max(0, int(t[k]) - int(HIT_LEAD_S * SAMPLE_RATE))


def ends_alone(data, c, beat_s) -> bool:
    """¿A deja de sonar con fuerza por sí sola justo después de c?"""
    body = loud_db(data[max(0, c - int(BODY_S * SAMPLE_RATE)):c])
    after = data[c + int(0.25 * beat_s * SAMPLE_RATE):c + int(2.0 * beat_s * SAMPLE_RATE)]
    if body is None:
        return False
    if len(after) < 2205:
        return True
    return _db(_blocks(_weighted(after), len(after))[0]) <= body - ALONE_DB


def next_end(data, c, limit_s):
    """Muestra (bloques de 20 ms) entre c y c + `limit_s` donde A se calla sola (`END_DB` por debajo de su cuerpo durante
    `END_HOLD_S`), o None."""
    np = dj_dsp._np()
    body = loud_db(data[max(0, c - int(BODY_S * SAMPLE_RATE)):c])
    block = SAMPLE_RATE // 50
    seg = data[c:c + int((limit_s + END_HOLD_S) * SAMPLE_RATE)]
    if body is None or len(seg) < block:
        return None
    hold = int(END_HOLD_S * 50)
    p = np.concatenate((_blocks(_weighted(seg), block), np.zeros(hold)))         # si la canción se acaba antes, eso es callarse
    loud = p > 10 ** ((body - END_DB) / 10.0)
    for i in range(1, len(loud) - hold + 1):
        if loud[i - 1] and not loud[i:i + hold].any():
            return c + i * block if i * block <= limit_s * SAMPLE_RATE else None
    return None


def has_base(data, bs, beat_s) -> bool:
    """¿B entra con bombo o bajo en sus tres primeros golpes?"""
    np = dj_dsp._np()
    x = data[bs:bs + int(BASE_BEATS * beat_s * SAMPLE_RATE)]
    if len(x) < 4410:
        return False
    low = dj_dsp._lowpass(x, 150.0, SAMPLE_RATE)
    total = float(np.square(x, dtype=np.float64).mean())
    return total > 1e-8 and _db(float(np.square(low).mean()) / total) >= BASE_SHARE_DB


def wet_gain(wet, b, a_end, base) -> float:
    """Ganancia de una cola (`wet`, desde el corte) para que en su primer golpe quede `MASK_BASE_DB` (B con base) o `MASK_OPEN_DB`
    (sin base) por debajo de B, sin contar los graves (tal cual si B calla: no hay nada que tapar). 0 si habría que dejarla tan baja
    frente a A (`a_end`) que no se oiría."""
    np = dj_dsp._np()
    n = min(len(wet), len(b), len(a_end))
    if n < 2205:
        return 0.0
    w, m, a = (_db(np.square(dj_dsp.kill_low(x), dtype=np.float64).mean()) for x in (wet[:n], b[:n], a_end[-n:]))
    if m < -50.0:
        return 1.0
    down = min(0.0, m + (MASK_BASE_DB if base else MASK_OPEN_DB) - w)
    return 10.0 ** (down / 20.0) if w + down > a + USELESS_DB else 0.0


def no_louder(x, ref):
    """x (float64) sin pasar del volumen percibido de `ref` (misma longitud), con una ganancia que se mueve despacio (0,4 s)."""
    np = dj_dsp._np()
    block = SAMPLE_RATE // 10
    if len(x) < 4 * block:
        return x
    px, pr = (np.convolve(np.pad(_blocks(_weighted(v), block), 2, mode="edge"), np.full(4, 0.25), mode="valid")[:len(x) // block]
              for v in (x, ref))
    gain = np.sqrt(np.minimum(1.0, (pr + 1e-9) / (px + 1e-9)))
    return x * np.interp(np.arange(len(x)), (np.arange(len(gain)) + 0.5) * block, gain)[:, None]


def jump_db(x, k) -> float:
    """Salto de timbre en la muestra k de x: diferencia media de nivel, por cuartos de octava de 60 a 12.000 Hz, entre los 0,8 s de
    antes y los de después."""
    np = dj_dsp._np()
    n = int(0.8 * SAMPLE_RATE)
    edges = 60.0 * 2.0 ** (np.arange(31) / 4.0)
    sides = []
    for part in (x[max(0, k - n):k], x[k:k + n]):
        power = np.zeros(2049)
        for i in range(0, max(1, len(part) - 4095), 2048):
            frame = part[i:i + 4096].mean(axis=1, dtype=np.float64)
            power += np.square(np.abs(np.fft.rfft(frame * np.hanning(len(frame)), n=4096)))
        total = np.concatenate(([0.0], np.cumsum(power / max(1, len(part)))))
        at = np.clip(np.round(edges * 4096 / SAMPLE_RATE).astype(int), 1, 2048)
        sides.append(10.0 * np.log10((total[at[1:] + 1] - total[at[:-1]]) / (at[1:] + 1 - at[:-1]) + 1e-9))
    return float(np.abs(sides[0] - sides[1]).mean())
