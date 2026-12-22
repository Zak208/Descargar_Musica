"""Qué se pisa cuando dos canciones suenan a la vez (modo DJ), medido en el audio de los tramos que se van a solapar y no con la
etiqueta de tono de la canción entera: si cantan las dos y cuánto chocan sus notas. Solo numpy; nunca lanza excepciones.

Voz (`voice_levels`): lo que está en el centro del estéreo y, a la vez, se mueve (con una ventana larga no es una nota quieta, como
un colchón o un sintetizador) y tiene notas (con una ventana corta no es un golpe): es la separación armónica y percusiva en dos
pasadas de Fitzgerald (2010). Contra las letras con tiempos de 32 canciones reales separa mejor que `structure.vocal` (área bajo la
curva de 0,91 contra 0,77).

Choque (`clash`): se suman las 12 notas de los medios de cada una y se mira cuánta energía cae en pares a un semitono, un tono o un
tritono. 0 es lo que da una canción consigo misma en otro momento; 1, la misma canción un semitono al lado."""
import logging
import math

from services import key_detect

logger = logging.getLogger(__name__)

RATE = 22050                            # se trabaja a la mitad de la frecuencia del motor
STEP_S = 0.1                            # una lectura cada tanto
LONG, SHORT = 4096, 512                 # ventanas de 186 y 23 ms
SPAN = 9                                # tramos o frecuencias de cada mediana
VOICE_HZ = (200.0, 4500.0)
VOICE_ON_DB = -39.0                     # canta desde aquí (con el volumen ya igualado a -14 LUFS, una voz normal da -29 ± 3 dB)
MID_HZ = (250.0, 2500.0)                # los medios que se cruzan en la mezcla (las bandas de `dj_dsp`)
CHROMA_FFT = 8192
NOTE_STEP_S = 0.25
PEAK_RATIO = 6.0                        # una nota sobresale así del fondo del tramo
PEAK_FLOOR = 0.01                       # y no está a más de 40 dB de la más fuerte del trozo (si no, es fuga de la ventana o silencio)
# lo que pesa cada distancia entre dos notas: semitono, tono y tritono (lo demás no molesta)
INTERVALS = {1: 1.0, 11: 1.0, 6: 0.6, 2: 0.35, 10: 0.35}
CLASH_SELF, CLASH_SEMITONE = 0.242, 0.311   # medido con 37 canciones: consigo misma y un semitono al lado


def _half(np, x):
    """El audio (n, 2) a la mitad de frecuencia (media de cada dos muestras: de sobra para lo que se mira, hasta 4,5 kHz)."""
    n = len(x) // 2 * 2
    return 0.5 * (x[0:n:2] + x[1:n:2]).astype(np.float32)


def _stft(np, x, size, hop):
    x = np.pad(x, (size // 2, size))
    frames = np.lib.stride_tricks.sliding_window_view(x, size)[::hop]
    return np.fft.rfft(frames * np.hanning(size).astype(np.float32), axis=1)


def _istft(np, spec, size, hop, n):
    frames = np.fft.irfft(spec, n=size, axis=1) * np.hanning(size)
    out = np.zeros(size + hop * len(frames) + size)
    norm = np.zeros_like(out)
    win = np.hanning(size) ** 2
    for i, f in enumerate(frames):
        out[i * hop:i * hop + size] += f
        norm[i * hop:i * hop + size] += win
    return (out / np.maximum(norm, 1e-3))[size // 2:size // 2 + n]


def _median(np, mag, axis):
    pad = [(0, 0), (0, 0)]
    pad[axis] = (SPAN // 2, SPAN // 2)
    view = np.lib.stride_tricks.sliding_window_view(np.pad(mag, pad, mode="edge"), SPAN, axis=axis)
    return np.partition(view, SPAN // 2, axis=-1)[..., SPAN // 2]


def _moving_share(np, mag, keep_steady):
    """Parte de cada punto que es una nota quieta (`keep_steady`) o lo contrario, por medianas en el tiempo y en la frecuencia."""
    steady, burst = _median(np, mag, 0) ** 2, _median(np, mag, 1) ** 2
    return (steady if keep_steady else burst) / (steady + burst + 1e-12)


def voice_levels(audio):
    """Nivel de la voz en dB cada `STEP_S` (array de numpy) de un trozo (n, 2) a 44.100 Hz, o None si no se pudo."""
    np = key_detect._numpy()
    if np is None or audio is None or len(audio) < LONG * 4:
        return None
    x = _half(np, audio)
    n = len(x)
    hop = LONG // 4
    left, right = _stft(np, x[:, 0], LONG, hop), _stft(np, x[:, 1], LONG, hop)
    mid, side = 0.5 * (left + right), 0.5 * np.abs(left - right)
    freqs = np.fft.rfftfreq(LONG, 1.0 / RATE)
    lo, hi = np.searchsorted(freqs, VOICE_HZ)
    spec = mid[:, lo:hi]
    mag = np.abs(spec)
    centre = np.clip(1.0 - 1.5 * side[:, lo:hi] / (mag + 1e-9), 0.0, 1.0)
    out = np.zeros_like(mid)
    out[:, lo:hi] = spec * centre * _moving_share(np, mag * centre, False)
    y = _istft(np, out, LONG, hop, n)
    hop = SHORT // 2
    spec = _stft(np, y.astype(np.float32), SHORT, hop)
    lo, hi = np.searchsorted(np.fft.rfftfreq(SHORT, 1.0 / RATE), VOICE_HZ)
    mag = np.abs(spec[:, lo:hi])
    power = ((mag * _moving_share(np, mag, True)) ** 2).sum(axis=1) * 2.0 / (SHORT * SHORT * 0.375)
    steps = int(n / RATE / STEP_S)
    block = np.minimum((np.arange(len(power)) * hop / RATE / STEP_S).astype(int), max(0, steps - 1))
    level = np.bincount(block, weights=power, minlength=steps) / np.maximum(np.bincount(block, minlength=steps), 1)
    return 10.0 * np.log10(level[:steps] + 1e-10)


def notes(audio):
    """Notas de los medios cada `NOTE_STEP_S`: array (tramos, 12), do = 0, con la afinación de 440 Hz. None si no se pudo."""
    np = key_detect._numpy()
    if np is None or audio is None or len(audio) < CHROMA_FFT * 2:
        return None
    x = _half(np, audio).mean(axis=1)
    hop = int(round(NOTE_STEP_S * RATE))
    freqs = np.fft.rfftfreq(CHROMA_FFT, 1.0 / RATE)
    lo, hi = np.searchsorted(freqs, MID_HZ)
    mag = np.abs(_stft(np, x, CHROMA_FFT, hop))[:, lo - 1:hi + 1]
    c = mag[:, 1:-1]
    peak = (c > mag[:, :-2]) & (c >= mag[:, 2:]) & (c > PEAK_RATIO * np.median(mag, axis=1, keepdims=True)) & (c > PEAK_FLOOR * c.max())
    weight = np.where(peak, c, 0.0) ** 0.6                          # comprimido: el oído no oye el doble de fuerte lo que mide el doble
    pitch = np.round(69.0 + 12.0 * np.log2(freqs[lo:hi] / 440.0)).astype(int) % 12
    out = np.zeros((len(c), 12))
    for k in range(12):
        out[:, k] = weight[:, pitch == k].sum(axis=1)
    return out[:int(len(x) / hop)]


def clash(notes_a, notes_b) -> float:
    """Cuánto chocan dos tramos que suenan a la vez (los arrays de `notes`, ya alineados): 0 como una canción consigo misma, 1 como
    a un semitono. La media de los tramos en que suenan notas de las dos."""
    np = key_detect._numpy()
    n = min(len(notes_a), len(notes_b))
    a, b = notes_a[:n], notes_b[:n]
    total = a.sum(axis=1) * b.sum(axis=1)
    raw = sum(w * (a * np.roll(b, -d, axis=1)).sum(axis=1) for d, w in INTERVALS.items())
    on = total > 0
    if not on.any():
        return 0.0
    return float(((raw[on] / total[on]).mean() - CLASH_SELF) / (CLASH_SEMITONE - CLASH_SELF))


def _smooth(np, values, width):
    return np.convolve(values, np.ones(width) / width, mode="same") if len(values) >= width else values


def measure(a, b, swap_s, half_s):
    """Qué se pisaría en una mezcla en que A y B (trozos ya alineados, con su volumen igualado) se cruzan en `swap_s` ± `half_s`:
    {"voices": segundos de ese cruce en que cantan las dos, "clash": cuánto chocan sus notas en él (ver `clash`), "a_before" y
    "b_before": segundos que canta cada una antes de `swap_s`}. None si no se pudo medir."""
    np = key_detect._numpy()
    try:
        n = min(len(a), len(b))
        voice_a, voice_b = voice_levels(a[:n]), voice_levels(b[:n])
        notes_a, notes_b = notes(a[:n]), notes(b[:n])
        if voice_a is None or notes_a is None:
            return None
        sings_a, sings_b = (_smooth(np, v, 3) > VOICE_ON_DB for v in (voice_a, voice_b))
        lo, hi = max(0.0, swap_s - half_s), swap_s + half_s
        i, j = int(lo / STEP_S), max(int(lo / STEP_S) + 1, int(math.ceil(hi / STEP_S)))
        p, q = int(lo / NOTE_STEP_S), max(int(lo / NOTE_STEP_S) + 1, int(math.ceil(hi / NOTE_STEP_S)))
        return {"voices": round(float((sings_a & sings_b)[i:j].sum()) * STEP_S, 2),
                "clash": round(clash(notes_a[p:q], notes_b[p:q]), 3),
                "a_before": round(float(sings_a[:int(swap_s / STEP_S)].sum()) * STEP_S, 2),
                "b_before": round(float(sings_b[:int(swap_s / STEP_S)].sum()) * STEP_S, 2)}
    except Exception as e:                                  # una ayuda nunca debe romper la mezcla
        logger.warning("no se pudo medir lo que se pisa: %s", e)
        return None
