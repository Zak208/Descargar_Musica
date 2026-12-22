"""Tipos de transición del modo DJ (fases 16 y 21): además de la mezcla con cambio de graves de `dj_dsp`, un corte en el compás,
eco de salida, filtro por barrido, reverb envolvente (reverb_wash), delay drop con ping-pong y mezcla inteligente con Mid-Carve;
y la regla que elige uno u otro según lo fiables que sean los datos de las dos canciones, la compatibilidad armónica y la energía.

Misma convención que `dj_dsp.render_transition`: `a` es el audio de A desde `plan.a_start_s`, `b` el de B ya
estirada de tempo y empezando donde entra (su primer fotograma es el primero de la mezcla), mono o estéreo, float32 a 44.100 Hz.
Mientras dura la mezcla, `a[i]` y `b[i]` suenan en el instante i de la salida en todos los tipos: B nunca se desplaza, así que
lo que va después (el cuerpo de B desde `b_start_s + length_s * tempo_ratio_b`) sigue en su sitio.

Tipos (constantes TYPE_*):
  blend            «mezcla»: `dj_dsp.render_transition` tal cual: fundido de potencia constante en medios y agudos y cambio de graves
                   en `plan.bass_swap_at` (40 ms). Lo mejor cuando las rejillas son fiables y los tonos encajan.
  cut_bar          «corte en el compás»: A suena sola hasta el instante del cambio de graves (`plan.bass_swap_at`, que el planificador
                   con rejillas pone en un comienzo de compás) y B sola desde ahí, de modo que lo primero que se oye de B es su golpe
                   fuerte. A baja en 5 ms y B sube en 2 ms, y las dos rampas acaban justo en el corte: el ataque del golpe de B queda
                   entero. Nunca suenan las dos canciones a la vez (más de 2 ms), así que ni el tono ni el tempo pueden chocar.
  echo_out         «eco de salida»: como el corte, pero el último golpe de A antes del corte se manda a un eco al tempo (3/4 de golpe,
                   realimentación 0,45, sin graves) cuya cola sigue sonando por encima de B. Los graves de A se cortan en el golpe de
                   entrada de B (el eco no lleva graves): nunca dos bombos. Sirve para tapar un final brusco de A o un corte entre
                   tempos muy distintos (el eco va al tempo de A y se apaga en unos segundos).
  filter           «filtro»: A pasa por un paso alto que sube de 20 Hz a 2 kHz (pierde graves y luego cuerpo) mientras B entra con
                   un paso bajo que se abre de 300 Hz a 20 kHz (al 85 % ya está abierto y en el último 15 % se funde con B sin
                   filtrar, para acabar exactamente en B). Volúmenes con el fundido de potencia constante y, encima, el mismo cambio de
                   graves de la mezcla (B no lleva graves hasta `bass_swap_at`). Las dos canciones suenan a la vez, pero con poco
                   contenido en común: es lo que se usa cuando los tonos chocan y el tempo se puede igualar.
  reverb_wash      «washout con reverb»: en el último compás A pierde los graves con un filtro que sube a 1800 Hz y se va a una
                   reverberación, sin sonar más fuerte que ella sola; desde el corte solo queda la cola, por debajo de B.
  delay_drop       «delay drop»: el último golpe de A se repite desde el corte al tempo de B (así las repeticiones caen en sus golpes),
                   alternando de lado y por debajo de B, que entra entera en su primer tiempo.
                   La cola de echo_out, delay_drop y reverb_wash nunca suena antes del corte (sumada a A la subía hasta 6 dB) y su nivel
                   se mide contra B (`dj_cuts.wet_gain`).
  eq_swap          «relevo por bandas»: lo que hace un DJ con el ecualizador (`dj_dsp.render_eq_swap`): entran los agudos de B, luego
                   se cruzan los medios alrededor del cambio de graves y el bajo pasa de una a otra en `bass_swap_at`. Es la mezcla
                   normal cuando las rejillas son fiables y los tonos encajan.
  eq_quick         «relevo rápido»: igual, pero los medios se cruzan en un 10 % de la mezcla: las dos melodías casi no coinciden.
                   Para tonos que chocan o no se saben.
  smart_filter_eq  «mezcla inteligente con Mid-Carve»: mezcla armónica con cruce Linkwitz-Riley de graves y atenuación dinámica
                   de medios vocales (Mid-Carve de -5 dB en 1-3 kHz) en A para evitar choque vocal y saturación en mezclas largas.
"""
import math

from services import camelot, dj_cuts, dj_dsp, dj_fx, dj_planner, mix_planner, mix_points
from services.mix_types import KIND_CUT, SAMPLE_RATE, BeatGrid, TransitionPlan

TYPE_BLEND = "blend"
TYPE_CUT_BAR = "cut_bar"
TYPE_ECHO_OUT = "echo_out"
TYPE_FILTER = "filter"
TYPE_REVERB_WASH = "reverb_wash"
TYPE_DELAY_DROP = "delay_drop"
TYPE_SMART_FILTER_EQ = "smart_filter_eq"
TYPE_VINYL_BRAKE = "vinyl_brake"
TYPE_BASS_SWAP_CLUB = "bass_swap_club"
TYPE_EDM_BUILD_DROP = "edm_build_drop"
TYPE_REGGAETON_DYNAMIC = "reggaeton_dynamic"
TYPE_POP_MELODIC = "pop_melodic"
TYPE_EQ_SWAP = "eq_swap"
TYPE_EQ_QUICK = "eq_quick"

TYPES = (
    TYPE_BLEND,
    TYPE_CUT_BAR,
    TYPE_ECHO_OUT,
    TYPE_FILTER,
    TYPE_REVERB_WASH,
    TYPE_DELAY_DROP,
    TYPE_SMART_FILTER_EQ,
    TYPE_VINYL_BRAKE,
    TYPE_BASS_SWAP_CLUB,
    TYPE_EDM_BUILD_DROP,
    TYPE_REGGAETON_DYNAMIC,
    TYPE_POP_MELODIC,
    TYPE_EQ_SWAP,
    TYPE_EQ_QUICK,
)
EQ_TYPES = (TYPE_EQ_SWAP, TYPE_EQ_QUICK)
# tipos en los que A y B no suenan a la vez: hasta el corte (`bass_swap_at`) solo A y desde ahí solo B (más la cola del efecto)
CUT_TYPES = (TYPE_CUT_BAR, TYPE_ECHO_OUT, TYPE_DELAY_DROP, TYPE_REVERB_WASH, TYPE_VINYL_BRAKE, TYPE_EDM_BUILD_DROP)
# nombre de cada tipo para enseñarlo (ventana de votos, avisos)
LABELS = {
    TYPE_BLEND: "mezcla larga", TYPE_CUT_BAR: "corte en el compás", TYPE_ECHO_OUT: "eco de salida", TYPE_FILTER: "filtro",
    TYPE_REVERB_WASH: "salida con reverb", TYPE_DELAY_DROP: "salida con delay", TYPE_SMART_FILTER_EQ: "filtro y ecualizador",
    TYPE_VINYL_BRAKE: "freno de vinilo", TYPE_BASS_SWAP_CLUB: "cambio de graves", TYPE_EDM_BUILD_DROP: "subida y drop",
    TYPE_REGGAETON_DYNAMIC: "relevo de reguetón", TYPE_POP_MELODIC: "fundido melódico", TYPE_EQ_SWAP: "relevo por bandas",
    TYPE_EQ_QUICK: "relevo rápido", "cut": "corte limpio",
}

CUT_A_RAMP_S = 0.005            # A baja en 5 ms hasta el corte
CUT_B_RAMP_S = 0.002            # B sube en 2 ms y está entera en el corte (el golpe no pierde el ataque)
ECHO_BEATS = 0.75               # retardo del eco de salida, en golpes
ECHO_FEEDBACK = 0.45
ECHO_LEVEL = 0.6                # primera repetición del eco respecto a A
ECHO_SEND_BEATS = 1.0           # cuánto de A (antes del corte) entra en el eco
ECHO_SEND_RAMP_S = 0.005
WET_LOW_HZ = (dj_dsp.LOW_HZ, 600.0, 1200.0)     # corte de graves de la cola: tonos que casan, a medias o sin saber, que chocan
WASH_BEATS = 4.0                # reverb_wash: golpes de antes del corte en que A se va lavando
DROP_REPEATS, DROP_FEEDBACK = 5, 0.45     # delay_drop: repeticiones y cuánto baja cada una
DROP_SIDE = 0.4                 # y lo que suena cada una en el lado contrario
DEFAULT_BPM = 120.0             # tempo que se supone para el eco si no se sabe
FOLD_FADE_S = 0.25              # render_typed: el eco que no cabe se baja a cero en este tiempo
FILTER_A = (20.0, 2000.0, 0.9)  # paso alto de A: de, a, fracción de la mezcla en que llega
FILTER_B = (300.0, 20000.0, 0.85)   # paso bajo de B
FILTER_DRY_S = 0.1              # al principio, A se funde de seco a filtrado en este tiempo (como mínimo)

MIN_GRID_CONFIDENCE = 0.4       # el mismo umbral que `track_analysis`: por debajo, la rejilla no es de fiar
SAFE_TEMPO_CHANGE = mix_planner.MAX_TEMPO_CHANGE    # más cambio de tempo que esto es una duda (B vuelve a su tempo poco a poco)
SHORT_MIX_S = 8.0               # una mezcla de hasta 8 s ya es «corta»
LONG_MIX_S = 16.0               # con tonos sin confirmar, una mezcla más larga que esto va con filtro
ABRUPT_OUTRO_S = 3.0            # un final de menos de 3 s es un final brusco
VOICES_S = 1.0                  # dos voces a la vez más de esto en el cruce: se cruzan los medios deprisa
CLASH_BAD = 0.4                 # notas que chocan de verdad (`overlap.clash`: 0 la misma canción, 1 un semitono al lado)


def _np():
    return dj_dsp._np()


def _check_kind(kind):
    if kind not in TYPES:
        raise ValueError(f"tipo de transición desconocido: {kind!r} (valen {', '.join(TYPES)})")


def _is_cut(plan, sample_rate) -> bool:
    return plan.kind == KIND_CUT or int(round(float(plan.length_s) * sample_rate)) <= 0


def base_length(a, b, plan, sample_rate: int = SAMPLE_RATE) -> int:
    """Fotogramas de la mezcla (sin la cola): round(length_s * sample_rate), o len(a) + len(b) con un plan de corte."""
    if _is_cut(plan, sample_rate):
        return len(a) + len(b)
    return int(round(float(plan.length_s) * sample_rate))


def _cut_point(plan, n: int, sample_rate: int) -> int:
    """Muestra del corte dentro de la mezcla: `plan.bass_swap_at`, con sitio para las rampas a los dos lados."""
    ra = int(round(CUT_A_RAMP_S * sample_rate))
    c = int(round(float(plan.bass_swap_at) * sample_rate))
    return min(max(c, min(ra, n)), max(0, n - 1))


def _dry_cut(a, b, c: int, sample_rate: int):
    """A hasta c (rampa de 5 ms que acaba en c) y B desde c (rampa de 2 ms que acaba en c), sobre la línea de la mezcla."""
    np = _np()
    n = len(a)
    ga = np.zeros(n, dtype=np.float64)
    gb = np.zeros(n, dtype=np.float64)
    ga[:c] = 1.0
    gb[c:] = 1.0
    ra = min(int(round(CUT_A_RAMP_S * sample_rate)), c)
    rb = min(int(round(CUT_B_RAMP_S * sample_rate)), c)
    if ra:
        ga[c - ra:c] = dj_dsp._ramp(ra, down=True)
    if rb:
        gb[c - rb:c] = dj_dsp._ramp(rb, down=False)
    return ga[:, None] * a + gb[:, None] * b


def wet_low_hz(tone_a, tone_b) -> float:
    """Desde qué frecuencia suena la cola de un efecto: cuanto peor casan los tonos, menos notas de A se dejan sobre B."""
    score = camelot.score(camelot.normalize(tone_a), camelot.normalize(tone_b))
    return WET_LOW_HZ[0 if score >= camelot.SCORE_GOOD else 1 if score > camelot.SCORE_BAD else 2]


def _echo_wet(a, c: int, bpm, sample_rate: int, low_hz: float = dj_dsp.LOW_HZ):
    """El eco del último golpe de A antes de la muestra c, sin graves (desde `low_hz`): (inicio en la línea de la mezcla, array float64)."""
    np = _np()
    beat = 60.0 / (bpm if bpm and bpm > 0 else DEFAULT_BPM)
    send_n = min(c, int(round(ECHO_SEND_BEATS * beat * sample_rate)))
    if send_n <= 0:
        return c, np.zeros((0, 2), dtype=np.float64)
    if not np.any(a[c - send_n:c]):
        return c, np.zeros((0, 2), dtype=np.float64)          # A en silencio: no hay eco (ni cola de ceros)
    send = dj_dsp.kill_low(a[c - send_n:c], low_hz, sample_rate).astype(np.float64)
    r = min(int(round(ECHO_SEND_RAMP_S * sample_rate)), send_n // 2)
    if r:
        send[:r] *= dj_dsp._ramp(r, down=False)[:, None]
        send[send_n - r:] *= dj_dsp._ramp(r, down=True)[:, None]
    delay = ECHO_BEATS * beat
    d = max(1, int(round(delay * sample_rate)))
    total = send_n + int(round(dj_fx.echo_tail_s(delay, ECHO_FEEDBACK) * sample_rate))
    wet = ECHO_LEVEL * dj_fx._echo_wet(send, d, ECHO_FEEDBACK, total)
    dj_fx._fade_out(wet, int(dj_fx.TAIL_FADE_S * sample_rate))    # a -60 dB ya casi no suena, pero que acabe en 0 exacto
    return c - send_n, wet


def _under(wet, a, c, b_after, bpm):
    """La cola `wet` (que empieza en el corte) al nivel en que no tapa la entrada de B, o vacía si así ya no se oiría."""
    if not len(wet) or not len(b_after):
        return wet
    beat = 60.0 / (bpm if bpm and bpm > 0 else DEFAULT_BPM)
    n = int(beat * SAMPLE_RATE)
    gain = dj_cuts.wet_gain(wet[:n], b_after[:n], a[:c], dj_cuts.has_base(b_after, 0, beat))
    return wet[:0] if gain <= 0.0 else wet * gain


def _render_echo_out(dry, a, c, bpm, sample_rate, limit_frames, b_after, low_hz=dj_dsp.LOW_HZ):
    """(mezcla, cola): `dry` es la mezcla sin eco; el eco del golpe anterior a c se suma encima. La cola es lo que pasa de
    len(dry), hasta `limit_frames` fotogramas en total (rampa de bajada donde se recorta)."""
    np = _np()
    n = len(dry)
    start, wet = _echo_wet(a, c, bpm, sample_rate, low_hz)
    start, wet = c, _under(wet[c - start:], a, c, b_after, bpm)       # nada antes del corte: sumado a A solo la sube de volumen
    keep = min(len(wet), max(0, limit_frames - start))
    if keep < len(wet):
        wet = wet[:keep].copy()
        dj_fx._fade_out(wet, min(keep, int(round((FOLD_FADE_S if limit_frames <= n else dj_fx.TAIL_FADE_S) * sample_rate))))
    total = max(n, start + len(wet))
    full = np.zeros((total, 2), dtype=np.float64)
    full[:n] = dry
    full[start:start + len(wet)] += wet
    return full[:n].astype(np.float32), full[n:].astype(np.float32)


def _render_delay_drop(dry, a, c: int, bpm, sample_rate: int, limit_frames: int, b_after, bpm_b=None,
                       low_hz: float = dj_dsp.LOW_HZ):
    """(mezcla, cola) para delay_drop: el último golpe de A se repite desde el corte al tempo de B (la figura de B más parecida al
    golpe de A), alternando de lado, sin graves y por debajo de B: las repeticiones caen en los golpes de la que entra."""
    np = _np()
    n = len(dry)
    beat = 60.0 / (bpm if bpm and bpm > 0 else DEFAULT_BPM)
    beat_b = 60.0 / bpm_b if bpm_b and bpm_b > 0 else beat
    step = min((beat_b * k for k in (0.5, 1.0, 2.0)), key=lambda v: abs(math.log(v / beat)))
    send_n = min(c, int(round(min(beat, step) * sample_rate)))
    d = max(1, int(round(step * sample_rate)))
    first = c - min(c, int(round(beat * sample_rate)))      # donde empieza el último golpe de A
    if send_n <= 0 or not np.any(a[first:first + send_n]):
        return dry[:n].astype(np.float32), np.zeros((0, 2), dtype=np.float32)
    send = dj_dsp.kill_low(a[first:first + send_n], low_hz, sample_rate).astype(np.float64)
    r = min(int(round(ECHO_SEND_RAMP_S * sample_rate)), send_n // 2)
    if r:
        send[:r] *= dj_dsp._ramp(r, down=False)[:, None]
        send[send_n - r:] *= dj_dsp._ramp(r, down=True)[:, None]
    wet = np.zeros((DROP_REPEATS * d + send_n, 2), dtype=np.float64)
    is_mono = np.array_equal(a[:, 0], a[:, 1])
    for k in range(DROP_REPEATS):
        side = (1.0, 1.0) if is_mono or k == 0 else ((1.0, DROP_SIDE) if k % 2 else (DROP_SIDE, 1.0))
        wet[k * d:k * d + send_n] += ECHO_LEVEL * DROP_FEEDBACK ** k * send * np.asarray(side)
    wet = _under(wet, a, c, b_after, bpm)
    keep = min(len(wet), max(0, limit_frames - c))
    if keep < len(wet):
        wet = wet[:keep].copy()
        dj_fx._fade_out(wet, min(keep, int(round((FOLD_FADE_S if limit_frames <= n else dj_fx.TAIL_FADE_S) * sample_rate))))
    full = np.zeros((max(n, c + len(wet)), 2), dtype=np.float64)
    full[:n] = dry
    full[c:c + len(wet)] += wet
    return full[:n].astype(np.float32), full[n:].astype(np.float32)


def _render_reverb_wash(dry, a, c: int, bpm, sample_rate: int, limit_frames: int, b_after):
    """(mezcla, cola) para reverb_wash: en el último compás antes de c, A pierde los graves con un barrido y gana reverberación, y
    desde c solo queda la cola, por debajo de B."""
    np = _np()
    n = len(dry)
    beat = 60.0 / (bpm if bpm and bpm > 0 else DEFAULT_BPM)
    first = max(0, c - int(round(WASH_BEATS * beat * sample_rate)))
    if c <= 0 or not np.any(a[max(first, c - int(round(beat * sample_rate))):c]):
        return dry[:n].astype(np.float32), np.zeros((0, 2), dtype=np.float32)
    part = a[first:c].astype(np.float64)
    washed = dj_fx.washout_reverb(part, decay_s=3.0, mix_start=0.0, mix_end=0.85, tail_s=4.0, sample_rate=sample_rate).astype(np.float64)
    if np.array_equal(a[:, 0], a[:, 1]):
        washed[:, 1] = washed[:, 0]
    w = _sweep_dry_blend(len(part), int(FILTER_DRY_S * sample_rate), at_start=True)[:, None]
    washed[:len(part)] = dj_cuts.no_louder(part * (1.0 - w) + washed[:len(part)] * w, part)
    ra = min(int(round(CUT_A_RAMP_S * sample_rate)), len(part))
    rest = _under(washed[len(part):], a, c, b_after, bpm).copy()
    if ra:                                                  # la seca acaba en el corte; la reverberación sigue, ya al nivel de la cola
        washed[len(part) - ra:len(part)] *= dj_dsp._ramp(ra, down=True)[:, None]
        rest[:ra] *= dj_dsp._ramp(ra, down=False)[:len(rest), None]
    keep = min(len(rest), max(0, limit_frames - c))
    if keep < len(rest):
        rest = rest[:keep].copy()
        dj_fx._fade_out(rest, min(keep, int(round((FOLD_FADE_S if limit_frames <= n else dj_fx.TAIL_FADE_S) * sample_rate))))
    full = np.zeros((max(n, c + len(rest)), 2), dtype=np.float64)
    full[:n] = dry
    full[first:c] = washed[:len(part)]
    full[c:c + len(rest)] += rest
    return full[:n].astype(np.float32), full[n:].astype(np.float32)


def _sweep_dry_blend(n: int, frames: int, at_start: bool):
    """Peso del audio filtrado: sube de 0 a 1 en los primeros `frames` (at_start) o baja de 1 a 0 en los últimos."""
    np = _np()
    w = np.ones(n, dtype=np.float64)
    frames = min(max(1, frames), n)
    u = np.arange(frames, dtype=np.float64) / frames
    s = u * u * (3.0 - 2.0 * u)
    if at_start:
        w[:frames] = s
    else:
        w[n - frames:] = 1.0 - s
    return w


def _render_filter(a, b, plan, sample_rate):
    np = _np()
    n = len(a)
    a64, b64 = a.astype(np.float64), b.astype(np.float64)
    fa = dj_fx.filter_sweep(a, "hp", FILTER_A[0], FILTER_A[1], sample_rate=sample_rate, end_at=FILTER_A[2]).astype(np.float64)
    fb = dj_fx.filter_sweep(b, "lp", FILTER_B[0], min(FILTER_B[1], sample_rate / 2.0 * 0.95), sample_rate=sample_rate,
                            end_at=FILTER_B[2]).astype(np.float64)
    wa = _sweep_dry_blend(n, max(int(FILTER_DRY_S * sample_rate), int(0.05 * n)), at_start=True)[:, None]
    wb = _sweep_dry_blend(n, int((1.0 - FILTER_B[2]) * n), at_start=False)[:, None]
    pa = a64 * (1.0 - wa) + fa * wa
    pb = b64 * (1.0 - wb) + fb * wb
    angle = (np.arange(n, dtype=np.float64) + 0.5) / n * (math.pi / 2.0)
    fade_a, fade_b = np.cos(angle), np.sin(angle)
    step = min(dj_dsp.SWAP_STEP_S, n / sample_rate)
    swap = min(max(float(plan.bass_swap_at), step / 2.0), n / sample_rate - step / 2.0)
    bass_b = dj_dsp.band_gains(n, [(swap - step / 2.0, 0.0), (swap + step / 2.0, 1.0)], sample_rate).astype(np.float64)
    bass_a = 1.0 - bass_b
    low_a = dj_dsp._lowpass(pa, dj_dsp.LOW_HZ, sample_rate)      # la banda grave de split_bands, con una sola FFT
    low_b = dj_dsp._lowpass(pb, dj_dsp.LOW_HZ, sample_rate)
    out = (fade_a[:, None] * pa + fade_b[:, None] * pb
           + (bass_a - fade_a)[:, None] * low_a + (bass_b - fade_b)[:, None] * low_b)
    return out.astype(np.float32)


def _render_smart_filter_eq(a, b, plan, sample_rate):
    """Mezcla inteligente con cambio de graves Linkwitz-Riley y Mid-Carve dinámico
    en el rango vocal (1-3 kHz) para evitar colisión de voces en mezclas largas."""
    np = _np()
    n = len(a)
    a64, b64 = a.astype(np.float64), b.astype(np.float64)

    # Mid-Carve en A: despeja rango vocal 1500 Hz
    a_carved = dj_dsp.mid_carve(a64, center_hz=1500.0, width_oct=1.2, gain_db=-5.0,
                                sample_rate=sample_rate).astype(np.float64)
    u = np.linspace(0.0, 1.0, n)
    carve_w = np.clip((u - 0.2) / 0.4, 0.0, 1.0)[:, None]
    pa = a64 * (1.0 - carve_w) + a_carved * carve_w
    pb = b64

    angle = (np.arange(n, dtype=np.float64) + 0.5) / n * (math.pi / 2.0)
    fade_a, fade_b = np.cos(angle), np.sin(angle)
    step = min(dj_dsp.SWAP_STEP_S, n / sample_rate)
    swap = min(max(float(plan.bass_swap_at), step / 2.0), n / sample_rate - step / 2.0)
    bass_b = dj_dsp.band_gains(n, [(swap - step / 2.0, 0.0), (swap + step / 2.0, 1.0)], sample_rate).astype(np.float64)
    bass_a = 1.0 - bass_b
    low_a = dj_dsp._lowpass(pa, dj_dsp.LOW_HZ, sample_rate)
    low_b = dj_dsp._lowpass(pb, dj_dsp.LOW_HZ, sample_rate)
    out = (fade_a[:, None] * pa + fade_b[:, None] * pb
           + (bass_a - fade_a)[:, None] * low_a + (bass_b - fade_b)[:, None] * low_b)
    return out.astype(np.float32)


def _render_vinyl_brake(dry, a, b, c: int, sample_rate: int):
    """Freno de vinilo (vinyl brake) en Track A antes del corte c, y Track B entra limpio en c."""
    np = _np()
    n = len(dry)
    out = np.zeros((n, 2), dtype=np.float32)
    brake_dur = min(1.2, max(0.2, c / sample_rate)) if c > 0 else 0.0
    if c > 0:
        a_cut = a[:c]
        out[:c] = dj_fx.vinyl_brake(a_cut, duration_s=brake_dur, sample_rate=sample_rate)
    if c < n:
        b_cut = b[len(b) - (n - c):]            # en un corte B va en su propia línea (empieza en 0); en una mezcla, en la de A
        rb = min(int(round(CUT_B_RAMP_S * sample_rate)), len(b_cut))
        if rb > 0:
            b_cut = b_cut.copy()
            b_cut[:rb] *= dj_dsp._ramp(rb, down=False)[:, None]
        out[c:] = b_cut
    return out


def render_typed_parts(a, b, plan: TransitionPlan, kind: str, bpm: float = None, sample_rate: int = SAMPLE_RATE,
                       tail_s: float = None, bpm_b: float = None, low_hz: float = dj_dsp.LOW_HZ, early_highs: float = 1.0):
    """(mezcla, cola) de la transición del tipo `kind`. Ver el docstring del módulo para la longitud de cada parte y cómo se
    encola la cola (se SUMA al cuerpo de B que sigue). `bpm`: el tempo de la mezcla (el de A; B ya va estirada a él), para el
    eco; sin él se supone 120. `tail_s`: máximo de cola en segundos (None = la que haga falta para que el eco caiga 60 dB;
    0 = sin cola, el eco se baja a cero al final de la mezcla). `bpm_b`: tempo de B si no va estirada al de A (un corte).
    `low_hz`: desde qué frecuencia suena la cola de echo_out y delay_drop (`wet_low_hz`). La cola de los tipos que no son echo_out es (0, 2).
    `early_highs`: ver `dj_dsp.eq_swap_gains` y la función del mismo nombre. ValueError si el tipo no existe."""
    np = _np()
    _check_kind(kind)
    a = dj_dsp._to_stereo(a)
    b = dj_dsp._to_stereo(b)
    empty = np.zeros((0, 2), dtype=np.float32)
    cut = _is_cut(plan, sample_rate)
    if kind == TYPE_BLEND or (cut and kind not in (TYPE_ECHO_OUT, TYPE_DELAY_DROP, TYPE_REVERB_WASH, TYPE_VINYL_BRAKE)):
        return dj_dsp.render_transition(a, b, plan, sample_rate), empty
    if cut:
        dry = dj_dsp.render_transition(a, b, plan, sample_rate).astype(np.float64)
        a_line, c = a, len(a)
    else:
        n = int(round(float(plan.length_s) * sample_rate))
        a, b = dj_dsp._fit(a, n), dj_dsp._fit(b, n)
        if kind == TYPE_FILTER:
            return _render_filter(a, b, plan, sample_rate), empty
        if kind == TYPE_SMART_FILTER_EQ:
            return _render_smart_filter_eq(a, b, plan, sample_rate), empty
        if kind == TYPE_BASS_SWAP_CLUB:
            return dj_dsp.render_bass_swap_strict(a, b, plan, sample_rate=sample_rate), empty
        if kind == TYPE_EDM_BUILD_DROP:
            return dj_dsp.render_edm_build_drop(a, b, plan, sample_rate=sample_rate), empty
        if kind == TYPE_REGGAETON_DYNAMIC:
            return dj_dsp.render_reggaeton_dynamic(a, b, plan, sample_rate=sample_rate), empty
        if kind == TYPE_POP_MELODIC:
            return dj_dsp.render_pop_melodic(a, b, plan, sample_rate=sample_rate), empty
        if kind in EQ_TYPES:
            return dj_dsp.render_eq_swap(a, b, plan, quick=kind == TYPE_EQ_QUICK, sample_rate=sample_rate,
                                         early_highs=early_highs), empty
        c = _cut_point(plan, n, sample_rate)
        dry = _dry_cut(a.astype(np.float64), b.astype(np.float64), c, sample_rate)
        if kind == TYPE_CUT_BAR:
            return dry.astype(np.float32), empty
        a_line = a

    limit = len(dry) + (10 ** 12 if tail_s is None else max(0, int(round(float(tail_s) * sample_rate))))
    if kind == TYPE_VINYL_BRAKE:
        return _render_vinyl_brake(dry, a_line, b, c, sample_rate), empty
    b_after = b if cut else b[c:]
    if kind == TYPE_ECHO_OUT:
        return _render_echo_out(dry, a_line, c, bpm, sample_rate, limit, b_after, low_hz)
    if kind == TYPE_DELAY_DROP:
        return _render_delay_drop(dry, a_line, c, bpm, sample_rate, limit, b_after, bpm_b if cut else None, low_hz)
    if kind == TYPE_REVERB_WASH:
        return _render_reverb_wash(dry, a_line, c, bpm, sample_rate, limit, b_after)
    return dry.astype(np.float32), empty


def render_typed(a, b, plan: TransitionPlan, kind: str, bpm: float = None, sample_rate: int = SAMPLE_RATE):
    """La transición del tipo `kind` como un solo array float32 (n, 2) de la longitud de `base_length` (exactamente
    round(plan.length_s * sample_rate) en una mezcla). Con «blend» es exactamente `dj_dsp.render_transition`. En echo_out
    el eco que no cabe se baja a cero al final de la mezcla; para conservarlo entero, usar `render_typed_parts`."""
    return render_typed_parts(a, b, plan, kind, bpm, sample_rate, tail_s=0.0)[0]


# ------------------------------------------------------------------ elección del tipo

def _reliable_grid(info):
    grid = info.get("beatgrid") if isinstance(info, dict) else None
    if not isinstance(grid, BeatGrid) or mix_planner._number(grid.bpm) is None:
        return None, "sin rejilla de golpes"
    conf = grid.confidence if isinstance(grid.confidence, (int, float)) else 0.0
    if conf < MIN_GRID_CONFIDENCE:
        return None, f"rejilla poco fiable (confianza {conf:.2f})".replace(".", ",")
    return grid, ""


def _bpm_of(info, grid):
    if grid is not None:
        return float(grid.bpm)
    return mix_planner._number(info.get("bpm")) if isinstance(info, dict) else None


def _pct(ratio) -> str:
    return f"{abs(ratio - 1.0) * 100:.1f} %".replace(".", ",")


def early_highs(overlap) -> float:
    """Cuánto se cruzan los agudos antes del cambio (`dj_dsp.eq_swap_gains`) según quién canta antes de él."""
    if overlap is None or overlap["a_before"] < VOICES_S:
        return 1.0
    return 0.0 if overlap["b_before"] >= VOICES_S else 0.5


def _overlap_problem(overlap) -> str:
    """Lo que se pisaría en el cruce de medios según `overlap.measure`, o «» si nada (o si no se midió)."""
    if overlap is None:
        return ""
    if overlap["voices"] >= VOICES_S:
        return f"cantan las dos a la vez {mix_points.fmt_seconds(overlap['voices'])} en el cruce"
    return "las notas de las dos chocan en el cruce" if overlap["clash"] >= CLASH_BAD else ""


def choose_type(a_info: dict, b_info: dict, plan: TransitionPlan, bpm_a: float = None,
                profile: str = None, heard: tuple = None, overlap: dict = None):
    """(tipo, motivo en español) para pasar de A a B con `plan` (el de `mix_planner.plan_transition`). `a_info` y `b_info`
    son las fichas de `mix_types` (duration_s o duration_ms, intro, outro, bpm, beatgrid, tone, energy; lo que falte cuenta
    como «no se sabe»). `bpm_a`: tempo de A si se sabe mejor que por la ficha. `profile`: 'club', 'radio' o 'chill'.
    `heard`: en un corte, lo que dice el audio: (¿A se acaba sola ahí?, ¿B entra con bombo y bajo?); None si no se ha mirado.
    Nunca falla."""
    a_info = a_info if isinstance(a_info, dict) else {}
    b_info = b_info if isinstance(b_info, dict) else {}
    grid_a, why_a = _reliable_grid(a_info)
    grid_b, why_b = _reliable_grid(b_info)
    tempo_a = mix_planner._number(bpm_a) or _bpm_of(a_info, grid_a) or mix_planner._number(a_info.get("bpm"))
    tempo_b = _bpm_of(b_info, grid_b) or mix_planner._number(b_info.get("bpm"))
    ratio = mix_planner.tempo_ratio(tempo_a, tempo_b)
    outro = mix_points.seconds(a_info, "outro")
    abrupt = outro is not None and outro < ABRUPT_OUTRO_S
    abrupt_note = f"la que suena acaba de golpe (final de {mix_points.fmt_seconds(outro)})" if abrupt else ""
    length = float(plan.length_s) if plan is not None else 0.0
    is_cut = plan is None or plan.kind == KIND_CUT or length <= 0

    energy_a = mix_planner._number(a_info.get("energy"))
    energy_b = mix_planner._number(b_info.get("energy"))

    # 1. Plan de corte
    if is_cut:
        far = ratio is not None and abs(ratio - 1.0) > mix_planner.MAX_TEMPO_CHANGE + 1e-9
        if heard is not None and tempo_a:
            alone, base = heard
            if alone:
                return TYPE_CUT_BAR, "corte limpio: la que suena se acaba sola y se deja sonar su propia cola"
            if not base:
                if profile == "chill":
                    return TYPE_REVERB_WASH, "salida con reverb: la que entra empieza sin base y la cola la envuelve"
                return TYPE_ECHO_OUT, "eco de salida: la que entra empieza sin base y el eco del último golpe hace de puente"
            if far or profile == "radio":
                what = f"tempos a {_pct(ratio)}" if far else "perfil Radio"
                return TYPE_DELAY_DROP, f"salida con delay: {what}; el último golpe se repite ya al tempo de la que entra"
            return TYPE_CUT_BAR, "corte limpio en el compás: la que entra trae su base y sigue el pulso"
        if tempo_a and (far or abrupt):
            what = f"tempos a {_pct(ratio)}" if far else abrupt_note
            if (energy_a is not None and energy_a >= 0.75) or profile == "radio":
                return TYPE_DELAY_DROP, f"delay drop con ping-pong: se corta ({what}) y el delay rítmico sostiene el cambio"
            return TYPE_ECHO_OUT, f"eco de salida: se corta ({what}) y el eco al tempo de la que suena tapa el corte"
        if profile == "radio" and tempo_a:
            return TYPE_DELAY_DROP, "delay drop: corte dinámico perfil Radio"
        return TYPE_CUT_BAR, "corte limpio en el compás: el plan ya era un corte" + ("" if tempo_a else " y no se sabe el tempo")

    # 2. Dudas sobre el ritmo: corta y limpia
    doubts = [w for w in (why_a and why_a + " en la que suena", why_b and why_b + " en la que entra") if w]
    if ratio is None:
        doubts.append("no se sabe el tempo de las dos")
    elif abs(ratio - 1.0) > SAFE_TEMPO_CHANGE + 1e-9:
        doubts.append(f"hay que cambiar el tempo un {_pct(ratio)} (más del {round(SAFE_TEMPO_CHANGE * 100)} %)")
    pisa = _overlap_problem(overlap)
    if doubts:
        if length <= SHORT_MIX_S + 1e-9:
            if pisa:
                return TYPE_EQ_QUICK, f"relevo rápido: {pisa}; " + "; ".join(doubts)
            return TYPE_BLEND, "mezcla corta: " + "; ".join(doubts)
        return TYPE_CUT_BAR, "corte en el compás (en vez de una mezcla larga): " + "; ".join(doubts)

    # 3. Final brusco (solo si la mezcla llega hasta él: una mezcla por frases acaba antes, con A ya fuera)
    a_dur = mix_points.seconds(a_info, "duration")
    if abrupt and (length <= SHORT_MIX_S + 1e-9 or not a_dur or plan.a_start_s + plan.bass_swap_at > a_dur - ABRUPT_OUTRO_S):
        if (energy_a is not None and energy_a >= 0.75) or profile == "radio":
            return TYPE_DELAY_DROP, "delay drop con ping-pong: " + abrupt_note
        if profile == "chill":
            return TYPE_REVERB_WASH, "reverb wash: salida suave con cola etérea tras final brusco"
        return TYPE_ECHO_OUT, "eco de salida: " + abrupt_note

    # 4. Caída pronunciada de energía o perfil Chill
    if profile == "chill":
        return TYPE_REVERB_WASH, "reverb wash: perfil Chill con transición etérea y cola envolvente"
    if energy_a is not None and energy_b is not None and (energy_a - energy_b) >= 0.35:
        return TYPE_REVERB_WASH, f"washout con reverb envolvente: caída notable de energía ({energy_a:.2f} a {energy_b:.2f})"

    # 5. Tonos
    tone_a, tone_b = camelot.normalize(a_info.get("tone")), camelot.normalize(b_info.get("tone"))
    key_score = camelot.score(tone_a, tone_b)
    if pisa and overlap["voices"] >= VOICES_S:
        return TYPE_EQ_QUICK, f"relevo rápido: {pisa}"
    if pisa or tone_a and tone_b and key_score <= camelot.SCORE_BAD:    # lo medido o la etiqueta: basta con que una avise
        fam_clash = dj_planner.classify_genre(a_info.get("genre"), bpm=tempo_a)
        dissonance = pisa or f"disonancia tonal ({tone_a} vs {tone_b})"
        if fam_clash == dj_planner.GENRE_HIPHOP:
            return TYPE_VINYL_BRAKE, f"freno de vinilo: {dissonance}, corte limpio con vinyl brake"
        if fam_clash == dj_planner.GENRE_REGGAETON:
            return TYPE_ECHO_OUT, f"eco de salida: {dissonance}, corte con eco rítmico para disolver choque"
        if energy_a is not None and energy_a >= 0.75 and (energy_a - (energy_b or 0.5)) > 0.2:
            return TYPE_REVERB_WASH, f"washout con reverb: {dissonance} y la reverb disuelve la disonancia"
        return TYPE_EQ_QUICK, f"relevo rápido: {pisa or f'los tonos chocan ({tone_a} y {tone_b})'}; se cruza el ritmo y las melodías casi no coinciden"
    if key_score < camelot.SCORE_GOOD:
        what = f"tonos que encajan a medias ({tone_a} y {tone_b})" if tone_a and tone_b else "no se sabe el tono de las dos"
        if length > LONG_MIX_S + 1e-9:
            return TYPE_EQ_QUICK, f"relevo rápido: {what} y la mezcla es larga ({mix_points.fmt_seconds(length)})"
        if length > SHORT_MIX_S + 1e-9:
            return TYPE_EQ_SWAP, f"relevo por bandas: {what}, pero la mezcla no es larga ({mix_points.fmt_seconds(length)})"
        return TYPE_BLEND, f"mezcla: {what}, pero la mezcla es corta ({mix_points.fmt_seconds(length)})"

    # 6. Adaptación profesional al género musical y flujo rítmico
    fam_a = dj_planner.classify_genre(a_info.get("genre"), bpm=tempo_a)
    fam_b = dj_planner.classify_genre(b_info.get("genre"), bpm=tempo_b)
    fam = fam_a or fam_b

    # House / Tech House / Techno:
    if fam == dj_planner.GENRE_HOUSE and length > SHORT_MIX_S:
        return TYPE_BASS_SWAP_CLUB, f"bass swap club: mezcla larga progresiva ({mix_points.fmt_seconds(length)}) House/Techno con barrido HPF y cambio estricto de graves en compás"

    # Reggaetón / Urbano / Dembow:
    if fam == dj_planner.GENRE_REGGAETON:
        return TYPE_REGGAETON_DYNAMIC, "mezcla urbana dinámica: tallado de medios vocales (-6 dB Mid-Carve) y cambio de ritmo en drop/estribillo"

    # Hip-Hop / Boom Bap / Trap:
    if fam == dj_planner.GENRE_HIPHOP:
        if length <= SHORT_MIX_S + 1e-9:
            return TYPE_VINYL_BRAKE, "freno de vinilo (vinyl brake): transición Hip-Hop con parada de motor al primer beat"
        return TYPE_DELAY_DROP, "delay drop con ping-pong: corte rítmico Hip-Hop/Trap"

    # Electrónica / EDM Festival:
    if fam == dj_planner.GENRE_EDM:
        return TYPE_EDM_BUILD_DROP, "build-up y drop EDM: subida de filtro HPF en ambas pistas y explosión de graves en el drop"

    # Pop / Comercial:
    if fam == dj_planner.GENRE_POP:
        return TYPE_POP_MELODIC, "fundido melódico Pop: alineación por compases, volumen compensado y ecualización de voces"

    # 7. Todo encaja: mezcla larga
    tones = "mismo tono" if tone_a == tone_b else f"tonos compatibles ({tone_a} y {tone_b})"
    if length > SHORT_MIX_S + 1e-9:
        return TYPE_EQ_SWAP, f"relevo por bandas: rejillas fiables, tempo igualable y {tones}"

    return TYPE_BLEND, f"mezcla corta con cambio de graves: rejillas fiables, tempo igualable y {tones}"
