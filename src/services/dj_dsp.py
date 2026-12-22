"""Ecualizador de 3 bandas y cambio de graves (bass swap) del modo DJ (fase 14), como funciones puras sobre arrays de audio.

Formato: arrays de numpy de forma (n, 2) (estéreo), float32, a 44.100 Hz (`mix_types.SAMPLE_RATE`). Una entrada de una sola
dimensión (n,) también vale en `split_bands` y `eq_apply` (devuelven lo mismo, de una dimensión); `render_transition` la
duplica en estéreo. numpy se carga solo cuando hace falta (`key_detect._numpy()`); sin él, las funciones lanzan RuntimeError.

Cómo se separan las bandas (`split_bands`) y por qué:
  Se usa un filtro de fase cero en el dominio de la frecuencia: se hace la FFT de todo el trozo, se multiplica por máscaras
  suaves y se vuelve atrás. Las máscaras son las respuestas en magnitud de un cruce Linkwitz-Riley de 8.º orden (48 dB por
  octava): graves = 1 / (1 + (f / f1)^8), agudos = (f / f2)^8 / (1 + (f / f2)^8), y los medios son todo lo que queda
  (1 menos graves menos agudos). Se eligió el 8.º y no el 4.º porque con 24 dB por octava el kill de graves dejaba pasar
  un bombo de 90 Hz a -36 dB (inaudible casi siempre, pero el objetivo es que no suenen dos bombos); con 48 dB baja a -70 dB
  y los medios quedan planos (±0,01 dB a 1 kHz), a cambio de una respuesta del filtro algo más larga (unos 2 ms, nada).
  Ventajas frente a las alternativas:
    * Reconstrucción perfecta por construcción: graves + medios + agudos = señal, salvo el redondeo de float32 (~1e-7). Con
      filtros en cascada (IIR) la suma solo es plana en magnitud y desfasada; aquí no hay desfase alguno.
    * Fase cero: ninguna banda se retrasa respecto a las otras ni a la señal original, de modo que el bombo (graves) y
      el resto de la mezcla siguen alineados al milisegundo cuando se cambian las ganancias por separado.
    * Cruces suaves: cada banda está a -6 dB en su frecuencia de cruce y las dos suman 0 dB.
    * Sin dependencias (scipy no está en la aplicación) y rápido: 60 s de estéreo se separan en menos de un segundo.
  El filtro no es causal (usa el futuro de la señal), y no importa: aquí se trabaja con trozos ya cargados en memoria, no en
  directo. Para que la FFT circular no meta el final en el principio, el trozo se rellena con silencio por el final antes de
  transformar y se recorta después (el relleno no afecta a la reconstrucción: la suma de las máscaras es 1 en todo el espectro)."""
import math

from services import key_detect
from services.mix_types import KIND_CUT, SAMPLE_RATE

LOW_HZ = 250.0                  # frecuencia de cruce entre graves y medios
HIGH_HZ = 2500.0                # frecuencia de cruce entre medios y agudos
SWAP_STEP_S = 0.04              # lo que dura el paso corto del cambio de graves (40 ms: sin clic y casi sin solapamiento)
CUT_RAMP_S = 0.005              # microrrampa del corte limpio y del final de un trozo que se queda corto
ORDER = 8                       # exponente de las máscaras (Linkwitz-Riley de 8.º orden: 48 dB por octava)
MIN_RAMP_S = 0.002              # un tramo de curva de ganancia no puede ser más corto que esto (si no, haría clic)


def _np():
    np = key_detect._numpy()
    if np is None:
        raise RuntimeError("dj_dsp necesita numpy")
    return np


def _fast_len(n: int) -> int:
    """Menor tamaño >= n cuyos únicos factores primos son 2, 3 y 5 (la FFT de numpy va rápida con ellos)."""
    best = 1 << max(0, (n - 1).bit_length())              # la potencia de dos siguiente siempre vale
    p5 = 1
    while p5 < best:
        p35 = p5
        while p35 < best:
            m = p35
            while m < n:
                m *= 2
            best = min(best, m)
            p35 *= 3
        p5 *= 5
    return best


def _as_2d(x):
    """(array float32 de (n, canales), era_unidimensional). Acepta (n,) y (n, canales)."""
    np = _np()
    arr = np.asarray(x)
    if arr.ndim == 1:
        return arr.astype(np.float32, copy=False).reshape(-1, 1), True
    if arr.ndim != 2:
        raise ValueError("el audio debe ser un array (n,) o (n, canales)")
    return arr.astype(np.float32, copy=False), False


def _to_stereo(x):
    """El audio como float32 de forma (n, 2) (un array de una dimensión o de un canal se duplica en los dos)."""
    np = _np()
    arr, _ = _as_2d(x)
    if arr.shape[1] == 1:
        arr = np.repeat(arr, 2, axis=1)
    elif arr.shape[1] != 2:
        raise ValueError("el audio debe ser mono o estéreo")
    return arr


def _check_cutoffs(low_hz: float, high_hz: float, sample_rate: int):
    if not 0.0 < low_hz < high_hz < sample_rate / 2.0:
        raise ValueError("hace falta 0 < low_hz < high_hz < sample_rate / 2")


def _spectrum(arr, low_hz: float, sample_rate: int):
    """(FFT de arr (n, canales) rellenado con silencio por el final, tamaño de la FFT, frecuencias de cada punto)."""
    np = _np()
    n = len(arr)
    pad = int(sample_rate * max(0.1, 20.0 / low_hz))      # de sobra para que la respuesta del filtro se apague
    size = _fast_len(n + pad)
    spec = np.fft.rfft(arr.T.astype(np.float64), n=size, axis=1)
    return spec, size, np.fft.rfftfreq(size, 1.0 / sample_rate)


def _low_mask(freqs, low_hz: float):
    return 1.0 / (1.0 + (freqs / low_hz) ** ORDER)


def _high_mask(freqs, high_hz: float):
    r8 = (freqs / high_hz) ** ORDER
    return r8 / (1.0 + r8)


def _lowpass(arr, low_hz: float, sample_rate: int):
    """Solo la banda grave, en float64 y forma (n, canales) (más barata que `split_bands` entera: una FFT y una inversa)."""
    np = _np()
    spec, size, freqs = _spectrum(arr, low_hz, sample_rate)
    low = np.fft.irfft(spec * _low_mask(freqs, low_hz), n=size, axis=1)[:, :len(arr)]
    return low.T


def split_bands(x, low_hz: float = LOW_HZ, high_hz: float = HIGH_HZ, sample_rate: int = SAMPLE_RATE):
    """Separa el audio en tres bandas: graves (hasta `low_hz`), medios y agudos (desde `high_hz`). Devuelve (low, mid, high),
    float32 y de la misma forma que `x`, con low + mid + high == x (error de redondeo de float32, del orden de 1e-7).
    Cada banda está a -6 dB en su cruce, con pendiente de 48 dB por octava; sin retraso entre bandas (fase cero)."""
    np = _np()
    _check_cutoffs(low_hz, high_hz, sample_rate)
    arr, was_1d = _as_2d(x)
    n = len(arr)
    if n == 0:
        empty = arr.copy()
        return empty, arr.copy(), arr.copy()
    spec, size, freqs = _spectrum(arr, low_hz, sample_rate)
    low = np.fft.irfft(spec * _low_mask(freqs, low_hz), n=size, axis=1)[:, :n].T
    high = np.fft.irfft(spec * _high_mask(freqs, high_hz), n=size, axis=1)[:, :n].T
    mid = arr.astype(np.float64) - low - high              # lo que queda: así la suma es exacta
    bands = tuple(b.astype(np.float32) for b in (low, mid, high))
    if was_1d:
        bands = tuple(b[:, 0] for b in bands)
    return bands


def band_gains(n: int, points, sample_rate: int = SAMPLE_RATE):
    """Curva de ganancia de `n` muestras a partir de puntos (tiempo_s, ganancia), para automatizar una banda en el tiempo.
    Entre dos puntos la curva es un paso suave (3t² - 2t³: sin escalón y sin pico de pendiente al empezar ni al acabar);
    antes del primero vale lo del primero y después del último, lo del último. Los puntos se ordenan por tiempo, y dos
    puntos casi juntos se separan al menos 2 ms (un salto instantáneo haría clic). Devuelve float32 de forma (n,).
    Ejemplo: band_gains(n, [(0, 1.0), (7.98, 1.0), (8.02, 0.0)]) mantiene la ganancia en 1 y la baja a 0 en 40 ms."""
    np = _np()
    if n <= 0:
        return np.zeros(0, dtype=np.float32)
    pts = sorted((float(t), float(g)) for t, g in points)
    if not pts:
        return np.ones(n, dtype=np.float32)
    times, gains = [pts[0][0]], [pts[0][1]]
    for t, g in pts[1:]:
        times.append(max(t, times[-1] + MIN_RAMP_S))
        gains.append(g)
    edges = [min(max(math.ceil(t * sample_rate), 0), n) for t in times]     # primera muestra de cada tramo
    out = np.empty(n, dtype=np.float32)
    out[:edges[0]] = gains[0]
    out[edges[-1]:] = gains[-1]
    for i in range(len(times) - 1):
        u = np.arange(edges[i], edges[i + 1], dtype=np.float64)
        u = (u / sample_rate - times[i]) / (times[i + 1] - times[i])
        out[edges[i]:edges[i + 1]] = gains[i] + (gains[i + 1] - gains[i]) * (u * u * (3.0 - 2.0 * u))
    return out


def eq_apply(x, low_gain=1.0, mid_gain=1.0, high_gain=1.0, low_hz: float = LOW_HZ, high_hz: float = HIGH_HZ,
             sample_rate: int = SAMPLE_RATE):
    """Ecualizador de 3 bandas: cada banda se multiplica por su ganancia (1.0 = igual, 0.0 = silenciada). Las ganancias
    pueden ser números (ecualizador estático) o arrays de una dimensión de n muestras (como los de `band_gains`).
    Con las tres a 1.0 devuelve la señal sin cambios. Devuelve float32 de la misma forma que `x`."""
    np = _np()
    arr, was_1d = _as_2d(x)
    if all(np.all(np.asarray(g) == 1.0) for g in (low_gain, mid_gain, high_gain)):
        return arr[:, 0].copy() if was_1d else arr.copy()
    low, mid, high = split_bands(arr, low_hz, high_hz, sample_rate)
    out = np.zeros(arr.shape, dtype=np.float64)
    for band, gain in ((low, low_gain), (mid, mid_gain), (high, high_gain)):
        g = np.asarray(gain, dtype=np.float64)
        out += band * (g.reshape(-1, 1) if g.ndim == 1 else g)
    out = out.astype(np.float32)
    return out[:, 0] if was_1d else out


def kill_low(x, low_hz: float = LOW_HZ, sample_rate: int = SAMPLE_RATE):
    """El audio sin los graves (el clásico «kill» del ecualizador de un DJ): medios y agudos intactos."""
    return eq_apply(x, low_gain=0.0, low_hz=low_hz, sample_rate=sample_rate)


def _fit(x, n: int):
    """Los primeros `n` fotogramas de x (n, 2). Si x es más corto, se rellena con silencio y los últimos 5 ms de lo que había
    se bajan a cero con una rampa (para no hacer clic). Devuelve float32 de forma (n, 2); copia, nunca la misma memoria."""
    np = _np()
    out = np.zeros((n, 2), dtype=np.float32)
    have = min(len(x), n)
    out[:have] = x[:have]
    if have < n and have > 0:
        r = min(int(CUT_RAMP_S * SAMPLE_RATE), have)
        out[have - r:have] *= _ramp(r, down=True)[:, None]
    return out


def _ramp(r: int, down: bool):
    """Rampa de coseno elevado de r muestras: de 1 a 0 (o de 0 a 1); acaba exactamente en 0 (o empieza en 0)."""
    np = _np()
    if r <= 0:
        return np.zeros(0, dtype=np.float32)
    if r == 1:
        return np.zeros(1, dtype=np.float32) if down else np.ones(1, dtype=np.float32)
    up = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, r))
    return (1.0 - up if down else up).astype(np.float32)


def _clean_cut(a, b):
    """Corte limpio: A entera con sus últimos 5 ms bajando a cero y B entera con sus primeros 5 ms subiendo desde cero."""
    np = _np()
    a = a.copy()
    b = b.copy()
    ra = min(int(CUT_RAMP_S * SAMPLE_RATE), len(a))
    rb = min(int(CUT_RAMP_S * SAMPLE_RATE), len(b))
    if ra:
        a[len(a) - ra:] *= _ramp(ra, down=True)[:, None]
    if rb:
        b[:rb] *= _ramp(rb, down=False)[:, None]
    return np.concatenate([a, b], axis=0)


def render_transition(a, b, plan, sample_rate: int = SAMPLE_RATE):
    """Mezcla el trozo de A con el de B durante `plan.length_s` con cambio de graves. Devuelve float32 de forma (n, 2).

    Qué se espera de las entradas:
      a  audio de A desde `plan.a_start_s` (el primer fotograma de `a` es ese instante); puede ser más largo que la mezcla
         (solo se usa lo que cabe) o más corto.
      b  audio de B ya estirado de tempo y empezando justo donde entra (su primer fotograma es el primero de la mezcla).
      Mono (n,) o de un canal se duplica en estéreo. El audio no se recorta ni se normaliza: la suma puede pasar de 1.0
      (que lo controle quien reproduzca o grabe).

    Qué devuelve:
      Mezcla (kind distinto de "cut" y length_s > 0): exactamente round(length_s * sample_rate) fotogramas. Si `a` o `b` tienen
      menos fotogramas que eso, se rellenan con silencio al final, con los últimos 5 ms de lo que había bajando a cero
      (nunca falla ni hace clic); si son más largos, lo que sobra se ignora. Un trozo vacío cuenta como silencio.
      Corte (kind == "cut" o length_s <= 0): len(a) + len(b) fotogramas, es decir, A entera (su trozo termina donde se
      corta) y B entera, una detrás de otra, con los últimos 5 ms de A y los primeros 5 ms de B en rampa para evitar clics.

    Cómo se mezcla:
      * Medios y agudos: fundido de potencia constante en toda la mezcla (A con cos, B con sen, de 0 a 90 grados).
        Con dos señales sin relación entre sí la potencia total se mantiene; si las dos fueran idénticas subiría 3 dB
        (es inevitable con cualquier fundido de potencia constante).
      * Graves (por debajo de 250 Hz): A los lleva entera hasta `plan.bass_swap_at` y B no los lleva hasta entonces; en ese
        instante los graves se pasan de una a otra con un paso corto y suave de 40 ms centrado en él (de A a B, con
        ganancias complementarias que suman 1). Como es una mezcla lineal de las dos, la amplitud de los graves nunca
        supera la mayor de las dos, y solo hay graves de las dos canciones a la vez durante ese paso. El momento del cambio
        se limita para que el paso quepa entero dentro de la mezcla.
    Como cada banda se mueve por separado y la separación es de fase cero y con reconstrucción perfecta, en el primer
    fotograma la salida es `a` y en el último, `b` (hasta ~1e-6, el fundido empieza y acaba en 0 y 1), sin saltos con lo que va
    antes ni después."""
    np = _np()
    a = _to_stereo(a)
    b = _to_stereo(b)
    length = int(round(float(plan.length_s) * sample_rate))
    if plan.kind == KIND_CUT or length <= 0:
        return _clean_cut(a, b)

    a = _fit(a, length)
    b = _fit(b, length)
    # Fundido de potencia constante (para medios y agudos), de 0 a 90 grados a lo largo de toda la mezcla
    angle = (np.arange(length, dtype=np.float64) + 0.5) / length * (math.pi / 2.0)
    fade_a, fade_b = np.cos(angle), np.sin(angle)
    # Cambio de graves: A baja de 1 a 0 y B sube de 0 a 1 en un paso suave centrado en el instante del cambio
    step = min(SWAP_STEP_S, length / sample_rate)
    swap = min(max(float(plan.bass_swap_at), step / 2.0), length / sample_rate - step / 2.0)
    bass_b = band_gains(length, [(swap - step / 2.0, 0.0), (swap + step / 2.0, 1.0)], sample_rate).astype(np.float64)
    bass_a = 1.0 - bass_b
    # salida = fade * (A completa) + (ganancia de graves - fade) * (graves de A), y lo mismo con B; equivale a ponerle a cada
    # banda su ganancia (graves con la suya y medios y agudos con el fundido), pero con una sola banda que separar
    out = (fade_a[:, None] * a + fade_b[:, None] * b
           + (bass_a - fade_a)[:, None] * _lowpass(a, LOW_HZ, sample_rate)
           + (bass_b - fade_b)[:, None] * _lowpass(b, LOW_HZ, sample_rate))
    return out.astype(np.float32)


# ------------------------------------------------------------------ relevo por bandas (como con los mandos de una mesa)

EQ_HIGH_SHARE = 0.4             # los agudos se cruzan en esta parte de la mezcla, desde el principio
EQ_HIGH_LATE = 0.1              # lo que quede por cruzar de los agudos, a cada lado del cambio de graves
EQ_MID_HALF = 0.25              # medios: medio cruce a cada lado del cambio de graves, en fracción de la mezcla
EQ_MID_HALF_QUICK = 0.05        # lo mismo en el relevo rápido (tonos que chocan): casi nunca suenan las dos melodías
EQ_MID_HINT = 0.22              # medios de B antes de su cruce (fracción de 90 grados: 0,22 es un 34 %), solo en el normal


def _swap_time(n: int, plan, sample_rate: int):
    """(instante del cambio de graves con sitio para el paso entero, lo que dura el paso, lo que dura la mezcla), en segundos."""
    length = n / sample_rate
    step = min(SWAP_STEP_S, length)
    return min(max(float(plan.bass_swap_at), step / 2.0), length - step / 2.0), step, length


def _ear_response(freqs, sample_rate: int):
    """Potencia con que el oído percibe cada frecuencia (filtro K de la norma BS.1770, el de los LUFS)."""
    np = _np()
    z = np.exp(-2j * np.pi * freqs / sample_rate)
    w, vh, q = math.tan(math.pi * 1681.97445 / sample_rate), 10 ** (3.99984385 / 20), 0.70717524
    vb = vh ** 0.49966677
    shelf = (((vh + vb * w / q + w * w) + 2 * (w * w - vh) * z + (vh - vb * w / q + w * w) * z * z)
             / ((1 + w / q + w * w) + 2 * (w * w - 1) * z + (1 - w / q + w * w) * z * z))
    w, q = math.tan(math.pi * 38.1354709 / sample_rate), 0.50032704
    high = (1 - z) ** 2 / (1 + 2 * (w * w - 1) / (1 + w / q + w * w) * z + (1 - w / q + w * w) / (1 + w / q + w * w) * z * z)
    return np.abs(shelf * high) ** 2


def ear_power(x, sample_rate: int = SAMPLE_RATE, hop_s: float = 0.05):
    """Potencia percibida (ver `_ear_response`) por bloques de `hop_s`, suma de los canales. El RMS a secas cuenta el subgrave como si se
    oyera igual que la voz: dos trozos con el mismo RMS pueden sonar a 6 dB."""
    np = _np()
    arr, _ = _as_2d(x)
    hop = int(hop_s * sample_rate)
    k = len(arr) // hop
    if k < 1:
        return np.zeros(0)
    spec, size, freqs = _spectrum(arr[:k * hop], LOW_HZ, sample_rate)
    y = np.fft.irfft(spec * np.sqrt(_ear_response(freqs, sample_rate)), n=size, axis=1)[:, :k * hop]
    return np.square(y).sum(axis=0).reshape(k, hop).mean(axis=1)


def ear_level(x, sample_rate: int = SAMPLE_RATE):
    """Nivel percibido de un trozo en LUFS (con las dos puertas de la norma: ni el silencio ni los huecos entre golpes cuentan), o
    None si no suena nada."""
    p = ear_power(x, sample_rate)
    p = p[p > 1e-5]                                         # -50 LUFS
    if not len(p):
        return None
    return -0.691 + 10.0 * math.log10(float(p[p > p.mean() / 10.0].mean()))


FIT_HOP_S = 0.1                 # `eq_fit`: resolución de las curvas de nivel
FIT_SMOOTH_S = 1.0              # y su suavizado (un golpe suelto no es un hueco)
FIT_FREE_DB = 2.0               # un bajón de hasta esto en una banda no cuenta
FIT_FREE_HIGH_DB = 4.0          # en los agudos, algo más: que B sea menos brillante no es un hueco, y dos platos a la vez ensucian
FIT_CAP_DB = 12.0               # y más de esto cuenta como esto
FIT_LOW_COST = (8.0, 8.0)       # adelantar o atrasar un compás el cambio de graves (lo saca de la frase): solo si ahorra más de esto (dB por segundo)
FIT_MID_COST = (1.5, 8.0)       # los medios: atrasarlos cuesta más, A seguiría cantando después de donde el plan la despide
FIT_MID_BARS = 1                # y se mueven un compás como mucho: ahí cambia quién canta, y eso lo decide el plan


def _hole(np, power, best, free=FIT_FREE_DB):
    """Lo que le falta a una banda para sonar como la más fuerte de las dos canciones en cada momento, en dB por segundo."""
    lost = 10.0 * np.log10(best / np.maximum(power, 1e-12))
    return float(np.clip(lost - free, 0.0, FIT_CAP_DB).sum() * FIT_HOP_S)


def eq_fit(a, b, plan, quick: bool = False, bars=None, sample_rate: int = SAMPLE_RATE):
    """Ajusta el relevo por bandas a lo que hay de verdad en cada canción: ninguna banda de A se retira antes de que B la tenga, ni
    se espera a B si A ya se ha quedado sin ella. Devuelve {"low": instante del cambio de graves, "mid": centro del cruce de
    medios, "high": (desde, hasta) en que se van los agudos de A}, en segundos de la mezcla, para `eq_swap_gains`. `bars`:
    comienzos de compás de A dentro de la mezcla (el bajo y los medios solo se mueven a uno de ellos); sin ellos, cada
    cuarto de segundo. Lo del plan se queda si no hay nada claramente mejor."""
    np = _np()
    n = int(round(float(plan.length_s) * sample_rate))
    swap, _, length = _swap_time(n, plan, sample_rate)
    hop = int(FIT_HOP_S * sample_rate)
    k = n // hop
    start = {"low": swap, "mid": swap, "high": (0.0, EQ_HIGH_SHARE * length)}
    if k < 10:
        return start
    kernel = np.ones(int(FIT_SMOOTH_S / FIT_HOP_S))
    edge = np.convolve(np.ones(k), kernel, "same")

    freqs = np.fft.rfftfreq(hop, 1.0 / sample_rate)
    low, high = _low_mask(freqs, LOW_HZ), _high_mask(freqs, HIGH_HZ)
    masks = np.stack([low, 1.0 - low - high, high]) ** 2
    window = np.sin(np.pi * (np.arange(hop) + 0.5) / hop).astype(np.float32)

    def levels(x):
        """Potencia de cada banda por bloques, con el espectro de cada bloque (mucho más barato que separar las bandas). Ventana de
        seno y medio solape: un golpe cuenta lo mismo caiga donde caiga en el bloque."""
        x, half = _fit(_to_stereo(x), n), hop // 2
        x = np.concatenate((np.zeros((half, 2), np.float32), x[:k * hop], np.zeros((hop, 2), np.float32)))
        power = np.zeros((k, 3))
        for at, part in ((0, 0.5), (half, 1.0), (hop, 0.5)):
            frames = x[at:at + k * hop].reshape(k, hop, 2) * window[None, :, None]
            power += part * (np.square(np.abs(np.fft.rfft(frames, axis=1))).sum(axis=2) @ masks.T)
        return [np.convolve(p, kernel, "same") / edge + 1e-9 for p in power.T * 2.0 / hop ** 2]

    pa, pb = levels(a), levels(b)
    best = [np.maximum(x, y) for x, y in zip(pa, pb)]
    t = (np.arange(k) + 0.5) * FIT_HOP_S
    bar = float(np.median(np.diff(bars))) if bars is not None and len(bars) > 1 else 2.0
    spots = [float(x) for x in (bars if bars is not None else np.arange(0.25, length, 0.25)) if 0.1 <= x <= length - 0.1]

    def pick(cost, move, reach):
        near = [x for x in spots if abs(x - swap) <= reach * bar + 0.01]
        return min([swap, *near], key=lambda x: cost(x) + move[x > swap] * abs(x - swap) / bar)

    low = pick(lambda c: _hole(np, np.where(t < c, pa[0], pb[0]), best[0]), FIT_LOW_COST, math.inf)

    up = np.sin(_ease(np, t, *start["high"]) * (math.pi / 2.0)) ** 2 * pb[2]     # los agudos de B entran como siempre

    def mid_cost(c):
        ga, gb = eq_mid_gains(k, plan, quick, 1.0 / FIT_HOP_S, c)
        return _hole(np, ga * ga * pa[1] + gb * gb * pb[1], best[1])

    mid = pick(mid_cost, FIT_MID_COST, FIT_MID_BARS)
    high, least = start["high"], None
    for width in (EQ_HIGH_SHARE * length, 0.2 * length):
        for lo in np.arange(0.0, length - width + 1e-6, max(0.25, 0.05 * length)):
            power = np.cos(_ease(np, t, lo, lo + width) * (math.pi / 2.0)) ** 2 * pa[2] + up
            over = np.clip(10.0 * np.log10(power / best[2]) - 1.5, 0.0, None).sum() * FIT_HOP_S
            cost = _hole(np, power, best[2], FIT_FREE_HIGH_DB) + 2.0 * float(over) + 4.0 * lo / length
            if least is None or cost < least - 1e-9:
                high, least = (float(lo), float(lo + width)), cost
    return {"low": low, "mid": mid, "high": high}


def _ease(np, t, lo, hi):
    u = np.clip((t - lo) / max(hi - lo, MIN_RAMP_S), 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def eq_mid_gains(n: int, plan, quick: bool = False, sample_rate: int = SAMPLE_RATE, center: float = None):
    """(medios de A, medios de B) del relevo por bandas: potencia constante, alrededor del cambio de graves (o de `center`)."""
    np = _np()
    swap, _, length = _swap_time(n, plan, sample_rate)
    swap = swap if center is None else center
    half = (EQ_MID_HALF_QUICK if quick else EQ_MID_HALF) * length
    lo, hi = max(0.0, swap - half), min(length, swap + half)
    points = [(0.0, 0.0), (lo, 0.0 if quick else EQ_MID_HINT), (hi, 1.0)] if lo > 0.05 * length else [(0.0, 0.0), (hi, 1.0)]
    angle = band_gains(n, points, sample_rate).astype(np.float64) * (math.pi / 2.0)
    return np.cos(angle), np.sin(angle)


def eq_swap_gains(n: int, plan, quick: bool = False, sample_rate: int = SAMPLE_RATE, fit: dict = None, early_highs: float = 1.0):
    """Ganancias del relevo por bandas: ((graves, medios, agudos) de A, (graves, medios, agudos) de B), arrays de n muestras.
    Orden de un DJ con el ecualizador: primero entran los agudos de B, luego sus medios y el bajo cambia de golpe en
    `plan.bass_swap_at`. Medios y agudos con potencia constante en cada banda (nunca suben las dos a la vez); los graves suman 1.
    Empieza con A sola (1, 1, 1) y (0, 0, 0) y acaba con B sola. `fit`: los momentos que da `eq_fit` (sin él, los fijos).
    `early_highs`: parte del cruce de agudos que se hace al principio; el resto espera al cambio. 1 si A no canta; 0 si cantan las
    dos (la voz de B sin medios son solo eses encima de la de A, que además se quedaría sin brillo) y 0,5 si solo canta A."""
    np = _np()
    swap, step, length = _swap_time(n, plan, sample_rate)
    fit = fit or {}
    low = min(max(fit.get("low", swap), step / 2.0), length - step / 2.0)
    low_b = band_gains(n, [(low - step / 2.0, 0.0), (low + step / 2.0, 1.0)], sample_rate).astype(np.float64)
    mid_a, mid_b = eq_mid_gains(n, plan, quick, sample_rate, fit.get("mid"))
    points = [(0.0, 0.0), (EQ_HIGH_SHARE * length, 1.0)]
    if early_highs < 1.0:
        swap = fit.get("mid", swap)                         # donde cambia quién canta
        late = max(0.0, swap - EQ_HIGH_LATE * length)
        points = [(0.0, 0.0), (min(EQ_HIGH_SHARE * length, late), early_highs), (late, early_highs),
                  (min(length, swap + EQ_HIGH_LATE * length), 1.0)]
    high = band_gains(n, points, sample_rate).astype(np.float64) * (math.pi / 2.0)
    gone = high
    if "high" in fit:
        gone = band_gains(n, [(fit["high"][0], 0.0), (fit["high"][1], 1.0)], sample_rate).astype(np.float64) * (math.pi / 2.0)
        gone = np.minimum(gone, high) if early_highs < 1.0 else gone       # y si A canta, no pierde el brillo antes de tiempo
    return (1.0 - low_b, mid_a, np.cos(gone)), (low_b, mid_b, np.sin(high))


def render_eq_swap(a, b, plan, quick: bool = False, sample_rate: int = SAMPLE_RATE, fit: dict = None, early_highs: float = 1.0):
    """Relevo por bandas (ver `eq_swap_gains`) de A a B durante `plan.length_s`. Mismas entradas y salida que
    `render_transition`; con un plan de corte, ese mismo corte."""
    length = int(round(float(plan.length_s) * sample_rate))
    if plan.kind == KIND_CUT or length <= 0:
        return render_transition(a, b, plan, sample_rate)
    gains_a, gains_b = eq_swap_gains(length, plan, quick, sample_rate, fit, early_highs)
    return (eq_apply(_fit(_to_stereo(a), length), *gains_a, sample_rate=sample_rate)
            + eq_apply(_fit(_to_stereo(b), length), *gains_b, sample_rate=sample_rate))


# ------------------------------------------------------------------ filtros modelados y tallado de medios

def resonant_filter(audio, cutoff_hz: float, kind: str = "lp", q: float = 0.707, order: int = 4,
                    sample_rate: int = SAMPLE_RATE):
    """Filtro resonante modelado (HPF o LPF) con factor de calidad Q musical.

    kind: 'lp' (paso bajo) o 'hp' (paso alto).
    cutoff_hz: frecuencia de corte en Hz (0 < cutoff_hz < sample_rate / 2).
    q: resonancia musical (0.1 a 10.0; 0.707 = Butterworth plano sin pico; > 1.0 realce en corte).
    order: orden del filtro (por defecto 4, caída de 24 dB/octava).
    Devuelve float32 con la misma forma que audio.
    Filtro de fase cero en frecuencia: no desfasa ni desalinea el audio."""
    np = _np()
    arr, was_1d = _as_2d(audio)
    n = len(arr)
    if n == 0:
        return np.zeros_like(arr) if not was_1d else np.zeros(0, dtype=np.float32)
    cutoff_hz = float(cutoff_hz)
    q = min(max(float(q), 0.1), 10.0)
    order = max(1, int(order))
    if not (0.0 < cutoff_hz < sample_rate / 2.0):
        raise ValueError("cutoff_hz debe estar entre 0 y sample_rate / 2")

    pad = int(sample_rate * max(0.1, 20.0 / max(cutoff_hz, 20.0)))
    size = _fast_len(n + pad)
    spec = np.fft.rfft(arr.T.astype(np.float64), n=size, axis=1)
    freqs = np.fft.rfftfreq(size, 1.0 / sample_rate)
    f = np.maximum(freqs, 1e-4)
    ratio = f / cutoff_hz

    denom = np.sqrt((1.0 - ratio ** 2) ** 2 + (ratio / q) ** 2)
    denom = np.maximum(denom, 1e-12)
    if kind == "lp":
        base_h = 1.0 / denom
    elif kind == "hp":
        base_h = (ratio ** 2) / denom
    else:
        raise ValueError("kind debe ser 'lp' o 'hp'")

    h = base_h ** (order / 2.0)
    filtered = np.fft.irfft(spec * h[None, :], n=size, axis=1)[:, :n].T
    out = filtered.astype(np.float32)
    return out.ravel() if was_1d else out


def mid_carve(audio, center_hz: float = 1500.0, width_oct: float = 1.0, gain_db: float = -6.0,
              sample_rate: int = SAMPLE_RATE):
    """Atenuación paramétrica de medios (Mid-Carve) para despejar el espacio de frecuencias
    vocales (800 Hz a 3 kHz) durante la mezcla simultánea de dos temas y evitar saturación o emborronamiento.

    center_hz: frecuencia central de la campana (por defecto 1500 Hz).
    width_oct: anchura en octavas de la campana.
    gain_db: ganancia en dB (por defecto -6 dB de atenuación)."""
    np = _np()
    arr, was_1d = _as_2d(audio)
    n = len(arr)
    if n == 0:
        return np.zeros_like(arr) if not was_1d else np.zeros(0, dtype=np.float32)
    center_hz = float(center_hz)
    gain_lin = 10.0 ** (float(gain_db) / 20.0)

    pad = int(sample_rate * 0.05)
    size = _fast_len(n + pad)
    spec = np.fft.rfft(arr.T.astype(np.float64), n=size, axis=1)
    freqs = np.fft.rfftfreq(size, 1.0 / sample_rate)
    f = np.maximum(freqs, 1e-4)

    bell = np.exp(-0.5 * (np.log2(f / center_hz) / max(0.1, width_oct / 2.0)) ** 2)
    mask = 1.0 + (gain_lin - 1.0) * bell

    filtered = np.fft.irfft(spec * mask[None, :], n=size, axis=1)[:, :n].T
    out = filtered.astype(np.float32)
    return out.ravel() if was_1d else out


def render_bass_swap_strict(a, b, plan, hpf_sweep_a: bool = True, kill_db: float = -24.0,
                            sample_rate: int = SAMPLE_RATE):
    """Mezcla profesional House / Techno con Bass Swap estricto y barrido HPF.

    - Ecualización activa estricta: en el compás del cambio (bass_swap_at), la pista saliente A
      corta sus graves a kill_db (-24 dB o silencio total) mientras la entrante B abre sus graves
      a 0 dB instantáneamente en el golpe 1.
    - Barrido HPF en A: en los compases previos al swap, un filtro paso alto barre suavemente
      de 25 a 300 Hz para despejar el espectro antes de la entrada del bombo de B.
    """
    np = _np()
    a = _to_stereo(a)
    b = _to_stereo(b)
    length = int(round(float(plan.length_s) * sample_rate))
    if plan.kind == KIND_CUT or length <= 0:
        return _clean_cut(a, b)

    a = _fit(a, length)
    b = _fit(b, length)

    step = min(SWAP_STEP_S, length / sample_rate)
    swap = min(max(float(plan.bass_swap_at), step / 2.0), length / sample_rate - step / 2.0)

    # Barrido HPF en A previo al cambio de graves para despejar el espectro
    if hpf_sweep_a and swap > 0.5:
        from services import dj_fx
        sweep_win = min(swap, 8.0)
        n_start = int((swap - sweep_win) * sample_rate)
        n_end = int(swap * sample_rate)
        if n_end > n_start:
            a_sub = a[n_start:n_end]
            a_sweep = dj_fx.filter_sweep(a_sub, "hp", 25.0, 300.0, sample_rate=sample_rate)
            a_proc = a.copy()
            a_proc[n_start:n_end] = a_sweep
            if n_end < length:
                a_proc[n_end:] = resonant_filter(a[n_end:], 300.0, kind="hp", sample_rate=sample_rate)
            a = a_proc

    # Fundido de potencia constante en medios y agudos
    angle = (np.arange(length, dtype=np.float64) + 0.5) / length * (math.pi / 2.0)
    fade_a, fade_b = np.cos(angle), np.sin(angle)

    # Curvas de bajos con corte estricto
    kill_lin = 10.0 ** (float(kill_db) / 20.0)
    bass_b = band_gains(length, [(swap - step / 2.0, 0.0), (swap + step / 2.0, 1.0)], sample_rate).astype(np.float64)
    bass_a = band_gains(length, [(swap - step / 2.0, 1.0), (swap + step / 2.0, kill_lin)], sample_rate).astype(np.float64)

    low_a = _lowpass(a, LOW_HZ, sample_rate)
    low_b = _lowpass(b, LOW_HZ, sample_rate)

    out = (fade_a[:, None] * a + fade_b[:, None] * b
           + (bass_a - fade_a)[:, None] * low_a
           + (bass_b - fade_b)[:, None] * low_b)
    from services import dj_fx
    return dj_fx.limit_peak(out.astype(np.float32))


def render_edm_build_drop(a, b, plan, sample_rate: int = SAMPLE_RATE):
    """Mezcla Electrónica / EDM Festival con Build-Up sincronizado y explosión de graves en el Drop.

    - Build-up (antes de bass_swap_at): filtro HPF subiendo progresivamente en ambas pistas
      hacia 1200 Hz con tensión creciente.
    - Drop (en bass_swap_at, golpe 1): Track A se corta a cero de inmediato y Track B
      explota con todo su espectro y pegada de graves en 0 dB.
    """
    np = _np()
    from services import dj_fx
    a = _to_stereo(a)
    b = _to_stereo(b)
    length = int(round(float(plan.length_s) * sample_rate))
    if plan.kind == KIND_CUT or length <= 0:
        return _clean_cut(a, b)

    a = _fit(a, length)
    b = _fit(b, length)
    n = length
    c = min(max(int(round(float(plan.bass_swap_at) * sample_rate)), 1), n - 1)

    # Tramo 1: Build-up antes del corte c
    a_build = a[:c]
    b_build = b[:c]
    fa_build = dj_fx.filter_sweep(a_build, "hp", 30.0, 1200.0, resonance=0.2, sample_rate=sample_rate)
    fb_build = dj_fx.filter_sweep(b_build, "hp", 150.0, 900.0, resonance=0.1, sample_rate=sample_rate)

    # Mezcla en build-up con volumen equilibrado
    t_b = np.linspace(0.0, 1.0, c)[:, None]
    build_mix = (1.0 - t_b * 0.4) * fa_build + (t_b * 0.6) * fb_build

    # Tramo 2: Drop tras el corte c (Track B entra al 100% con toda su potencia)
    b_drop = b[c:]

    out = np.zeros((n, 2), dtype=np.float32)
    # Rampa de salida de 3 ms en A para caída contundente sin clic digital
    r_cut = min(int(0.003 * sample_rate), c)
    if r_cut > 0:
        build_mix[-r_cut:] *= _ramp(r_cut, down=True)[:, None]
    out[:c] = build_mix.astype(np.float32)

    # Entrada de B en el drop
    out[c:] = b_drop
    return dj_fx.limit_peak(out.astype(np.float32))


def render_reggaeton_dynamic(a, b, plan, sample_rate: int = SAMPLE_RATE):
    """Mezcla Reggaetón / Urbano / Dembow con tallado vocal (Mid-Carve -6 dB) y cambio rítmico.

    Evita el emborronamiento y solapamiento de dos líneas vocales compitiendo a la vez,
    y realiza un cambio de graves contundente sincronizado con el dembow.
    """
    np = _np()
    a = _to_stereo(a)
    b = _to_stereo(b)
    length = int(round(float(plan.length_s) * sample_rate))
    if plan.kind == KIND_CUT or length <= 0:
        return _clean_cut(a, b)

    a = _fit(a, length)
    b = _fit(b, length)

    # Mid-Carve vocal en Track A (-6 dB en 1400 Hz) para despejar la voz entrante
    a_carved = mid_carve(a, center_hz=1400.0, width_oct=1.2, gain_db=-6.0, sample_rate=sample_rate)
    # Rampa gradual de activación del mid carve
    u = np.linspace(0.0, 1.0, length)[:, None]
    a_proc = a * (1.0 - u) + a_carved * u

    angle = (np.arange(length, dtype=np.float64) + 0.5) / length * (math.pi / 2.0)
    fade_a, fade_b = np.cos(angle), np.sin(angle)

    step = min(SWAP_STEP_S, length / sample_rate)
    swap = min(max(float(plan.bass_swap_at), step / 2.0), length / sample_rate - step / 2.0)
    bass_b = band_gains(length, [(swap - step / 2.0, 0.0), (swap + step / 2.0, 1.0)], sample_rate).astype(np.float64)
    bass_a = 1.0 - bass_b

    low_a = _lowpass(a_proc, LOW_HZ, sample_rate)
    low_b = _lowpass(b, LOW_HZ, sample_rate)

    out = (fade_a[:, None] * a_proc + fade_b[:, None] * b
           + (bass_a - fade_a)[:, None] * low_a
           + (bass_b - fade_b)[:, None] * low_b)
    from services import dj_fx
    return dj_fx.limit_peak(out.astype(np.float32))


def render_pop_melodic(a, b, plan, sample_rate: int = SAMPLE_RATE):
    """Mezcla Pop / Comercial con alineación melódica, volumen compensado y ecualización vocal.

    Compensa medios suaves (-3.5 dB) y mantiene potencia acústica constante en las frases.
    """
    np = _np()
    a = _to_stereo(a)
    b = _to_stereo(b)
    length = int(round(float(plan.length_s) * sample_rate))
    if plan.kind == KIND_CUT or length <= 0:
        return _clean_cut(a, b)

    a = _fit(a, length)
    b = _fit(b, length)

    # Atenuación suave de medios en A (-3.5 dB) para armonizar voces
    a_carved = mid_carve(a, center_hz=1600.0, width_oct=1.0, gain_db=-3.5, sample_rate=sample_rate)
    u = np.linspace(0.0, 1.0, length)[:, None]
    a_proc = a * (1.0 - u * 0.7) + a_carved * (u * 0.7)

    angle = (np.arange(length, dtype=np.float64) + 0.5) / length * (math.pi / 2.0)
    fade_a, fade_b = np.cos(angle), np.sin(angle)

    step = min(SWAP_STEP_S, length / sample_rate)
    swap = min(max(float(plan.bass_swap_at), step / 2.0), length / sample_rate - step / 2.0)
    bass_b = band_gains(length, [(swap - step / 2.0, 0.0), (swap + step / 2.0, 1.0)], sample_rate).astype(np.float64)
    bass_a = 1.0 - bass_b

    low_a = _lowpass(a_proc, LOW_HZ, sample_rate)
    low_b = _lowpass(b, LOW_HZ, sample_rate)

    out = (fade_a[:, None] * a_proc + fade_b[:, None] * b
           + (bass_a - fade_a)[:, None] * low_a
           + (bass_b - fade_b)[:, None] * low_b)
    from services import dj_fx
    return dj_fx.limit_peak(out.astype(np.float32))
