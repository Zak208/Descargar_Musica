"""Elegir el momento del cambio estudiando las dos canciones (modo DJ). Lo usa `mix_planner` cuando se sabe dónde están los
estribillos de alguna de las dos (`song_map`).

Puro, sin Qt ni numpy. En vez de partir del final de la canción que suena (A), prueba todos los comienzos de compás de su segunda
mitad, con mezclas de 16, 8 y 4 compases, varias entradas de la que viene (B) y todos los cambios de graves posibles, y pone a
cada combinación un coste. Gana la más barata. Lo que encarece, de más a menos:

- que A pierda el mando en mitad de un estribillo, o justo cuando va a empezar otro (se corta el temazo);
- que B entre con su estribillo ya empezado, que se quede debajo de A o que se lo salte;
- cortar a A a mitad de una frase cantada, y que canten las dos a la vez;
- tramos sin bajo o con A ya apagada, y los dos cuerpos a la vez mucho rato;
- irse de A demasiado pronto y dejar estribillos suyos sin sonar;
- no caer en un comienzo de frase (de la rejilla o contado desde un estribillo).

Los pesos van en «segundos de mezcla mala» y están ajustados con 37 canciones reales y sus letras (ver `docs/MOTOR_DJ.md`)."""
import math

from services import mix_points, song_map
from services.mix_types import KIND_BLEND, KIND_CUT, TransitionPlan

STEP_S = 0.25                   # resolución de las curvas
EARLIEST = 0.6                  # A no se va antes de esta parte de la canción
LENGTHS = (16, 8, 4)            # compases de mezcla que se prueban (hasta los pedidos)
FREE_BARS = 2                   # B puede asomar en los últimos compases de un estribillo de A (solo agudos)
EDGE_BARS = 1.0                 # a menos de esto del principio de un estribillo se considera que aún no ha empezado...
END_BARS = 0.4                  # ...y a menos de esto del final, que ya ha acabado
W_INSIDE = 14.0                 # el cambio cae en pleno estribillo
W_TEASE = 12.0                  # A se va cuando empieza (o va a empezar) otro estribillo
TEASE_BARS = 2
W_CHORUS_PRE, W_CHORUS_POST = 2.0, 3.0      # por segundo de estribillo de A tapado antes y después del cambio de graves
W_B_BURIED = 3.0                # por segundo de estribillo de B debajo de A
W_B_LATE = 40.0                 # B entra con el estribillo ya empezado (peor que entrar floja: su principio de verdad nunca suena a error)
W_B_MISSED = 6.0                # estribillo de B que se salta
W_LINE = 7.0                    # el cambio parte una frase cantada de A
W_VOICES = 1.0                  # por segundo con las dos cantando
W_BASS = 2.0                    # por segundo y por lo que falta de bajo (curva de 0 a 1)
W_FADED = 20.0                  # por segundo y por lo que le falta de volumen a la que manda (curva de 0 a 1: 0,1 son 3 dB)
FADED_FREE = 0.07               # hasta aquí no se nota
W_FADED_TAIL = 0.3              # lo mismo para A cuando ya ha cedido el mando, con este peso
SETTLE_S = 4.0                  # y B tiene que sonar con fuerza también estos segundos después de la mezcla
W_BODIES = 0.6                  # por segundo de los dos cuerpos a la vez que pasa de BODY_BARS
BODY_BARS = 4
W_DROPS = 10.0                  # dos drops a la vez
W_SHORTER = 1.0                 # por cada vez que la mezcla se queda en la mitad de compases
W_LEFT = 6.0                    # por la parte de A que no suena
W_EARLY, EARLY = 40.0, 0.7      # y mucho más si se va antes de aquí
W_UNHEARD = 9.0                 # por cada estribillo de A que no llega a sonar
W_SKIP = 0.08                   # por segundo de B que se salta
PHRASE_COST = {8: 0.0, 4: 1.0, 2: 2.5, 1: 4.0}
CUT_MARGIN = 30.0               # con tempos compatibles, un corte solo si mejora la mejor mezcla en más de esto


class _Curve:
    """Curva con medias en tiempo constante (sumas acumuladas cada `STEP_S`)."""

    def __init__(self, duration, spans=None, seconds=None):
        n = max(1, int(math.ceil(duration / STEP_S)))
        values = [0.0] * n
        for s, e in spans or ():
            for i in range(max(0, round(s / STEP_S)), min(n, round(e / STEP_S))):
                values[i] = 1.0
        if seconds:
            values = [float(seconds[min(len(seconds) - 1, int(i * STEP_S))]) for i in range(n)]
        self.total, self.n = [0.0], n
        for v in values:
            self.total.append(self.total[-1] + v)

    def area(self, t0, t1) -> float:
        """Integral entre dos instantes, en segundos."""
        i, j = (min(self.n, max(0, round(t / STEP_S))) for t in (t0, t1))
        return (self.total[j] - self.total[i]) * STEP_S if j > i else 0.0

    def mean(self, t0, t1) -> float:
        i, j = (min(self.n, max(0, round(t / STEP_S))) for t in (t0, t1))
        return (self.total[j] - self.total[i]) / (j - i) if j > i else 0.0


def _snapped(spans, grid) -> list:
    """Los estribillos ajustados a compases: empiezan en el compás más cercano y duran un múltiplo de 4 si casi lo hacen (la letra
    acaba antes que la frase musical)."""
    if grid is None:
        return list(spans)
    out = []
    for s, e in spans:
        first = round(grid.bar_at(s))
        bars = grid.bar_at(e) - first
        phrase = 4 * max(1, round(bars / 4))
        length = phrase if -0.5 <= phrase - bars <= 2.0 else max(1, math.ceil(bars - 0.25))
        out.append((max(0.0, grid.bar_time(first)), grid.bar_time(first + length)))
    return out


def _median(values):
    return sorted(values)[len(values) // 2] if values else 0.0


class _Song:
    """Lo que hay que saber de una canción, ya preparado para preguntar deprisa."""

    def __init__(self, info, grid):
        self.grid = grid
        self.duration = mix_points.seconds(info, "duration")
        self.full = mix_points.seconds(info, "full") or self.duration      # la duración de verdad, si `duration` va recortada
        self.intro = mix_points.seconds(info, "intro") or 0.0
        self.outro = mix_points.seconds(info, "outro") or 0.0
        found = song_map.of(info) or {"chorus": [], "voice": []}
        self.chorus = [(s, min(e, self.full)) for s, e in _snapped(found["chorus"], grid) if s < self.duration]
        self.voice = found["voice"]
        st = info.get("structure") if isinstance(info.get("structure"), dict) else {}
        self.events = st.get("events")
        self.in_chorus = _Curve(self.duration, self.chorus)
        self.sings = _Curve(self.duration, self.voice)
        self.bass = _Curve(self.duration, seconds=st["bass"]) if st.get("bass") else None
        self.energy = _Curve(self.duration, seconds=st["energy"]) if st.get("energy") else None
        self.bass_ref, self.energy_ref = _median(st.get("bass")), _median(st.get("energy"))
        self.anchors = [round(grid.bar_at(t)) for span in self.chorus for t in span] if grid is not None else []
        self.edge = EDGE_BARS * grid.bar_s if grid is not None else 2.0

    def phrase_cost(self, t) -> float:
        if self.grid is None:
            return 0.0
        bar = round(self.grid.bar_at(t))
        for multiple in (8, 4, 2):
            if bar % multiple == 0 or any((bar - a) % multiple == 0 for a in self.anchors):
                return PHRASE_COST[multiple]
        return PHRASE_COST[1]

    def bars_between(self, low, high) -> list:
        g = self.grid
        return [g.bar_time(k) for k in range(math.ceil(g.bar_at(low) - 1e-6), math.floor(g.bar_at(high) + 1e-6) + 1)]

    def low_bass(self, t0, t1) -> float:
        """Segundos sin bajo, contados por lo que falta para el bajo normal de la canción."""
        return max(0.0, self.bass_ref - self.bass.mean(t0, t1)) * (t1 - t0) if self.bass is not None and t1 > t0 else 0.0

    def faded(self, t0, t1) -> float:
        return max(0.0, self.energy_ref - self.energy.mean(t0, t1) - FADED_FREE) * (t1 - t0) if self.energy is not None and t1 > t0 else 0.0


def _leave_cost(a: _Song, t: float) -> float:
    """Lo que cuesta que A pierda el mando en el instante `t`."""
    cost = W_LEFT * (1.0 - t / a.full) + W_EARLY * max(0.0, EARLY - t / a.full)
    bar = a.grid.bar_s if a.grid is not None else 2.0
    for s, e in a.chorus:
        if s + a.edge < t < e - END_BARS * bar:
            cost += W_INSIDE
        elif s >= t - a.edge:
            cost += W_UNHEARD + (W_TEASE if s <= t + TEASE_BARS * bar else 0.0)
    if any(s + 0.4 < t < e - 0.4 for s, e in a.voice):
        cost += W_LINE
    return cost


def _enter_cost(b: _Song, t: float) -> float:
    """Lo que cuesta que B empiece a sonar desde su instante `t`."""
    cost = W_SKIP * t + b.phrase_cost(t)
    for s, e in b.chorus:
        if s + max(0.5, b.edge / 2) < t < e - 0.5:
            cost += W_B_LATE
        elif e <= t + 0.5:
            cost += W_B_MISSED
    return cost


def _entries(b: _Song, groove, length, ratio, limit) -> list:
    """Entradas de B que se prueban en una mezcla de `length` segundos."""
    wanted = [0.0, b.intro - length * ratio]
    if groove is not None:
        wanted += [groove - length * ratio * f for f in (0.25, 0.5, 0.75)]
    if b.chorus:
        wanted += [b.chorus[0][0] - length * ratio * f for f in (0.5, 0.75, 1.0)]
    if b.grid is None:
        return sorted({round(max(0.0, t), 3) for t in wanted if t <= limit})
    first = math.ceil(b.grid.bar_at(0.0) - 1e-6)
    bars = {max(first, round(b.grid.bar_at(t))) for t in wanted}
    return [t for t in sorted(b.grid.bar_time(k) for k in bars) if 0.0 <= t <= limit]


def _best_blend(a: _Song, b: _Song, ratio, bars, groove, short_s):
    """(coste, inicio en A, entrada de B, duración, cambio de graves, compases) de la mejor mezcla, o None si no cabe ninguna."""
    from services import structure                       # aquí para no obligar a tener numpy al importar el planificador
    best = None
    earliest = min(a.full * EARLIEST, a.duration * 0.9)
    gridded = a.grid is not None and b.grid is not None
    lengths = [(n, n * a.grid.bar_s) for n in LENGTHS if n <= max(4, bars)] if gridded else [(0, short_s)]
    body_b = b.intro if groove is None else groove
    for n, length in lengths:
        if (length > mix_points.MAX_MIX_S or length * ratio > b.duration / mix_points.TRACK_SHARE + 1e-6
                or a.duration - length < earliest):
            continue
        latest = a.duration - length
        if gridded:
            starts, swaps = a.bars_between(earliest, latest), [k * a.grid.bar_s for k in range(max(1, n // 4), n)]
        else:
            starts = [t for t in {latest, *(e for _, e in a.chorus), *(e for _, e in a.voice)} if earliest <= t <= latest]
            swaps = [length / 2]
        entries = [(e, _enter_cost(b, e)) for e in _entries(b, groove, length, ratio, b.duration / 2)
                   if e + length * ratio + 1.0 <= b.duration]
        shorter = W_SHORTER * math.log2(max(1.0, bars / n)) if n else 0.0
        free = FREE_BARS * a.grid.bar_s if gridded else 2.0
        for x0 in starts:
            fixed_a = shorter + a.phrase_cost(x0)
            leave = [(sw, _leave_cost(a, x0 + sw) + W_CHORUS_PRE * max(0.0, a.in_chorus.area(x0, x0 + sw) - free)
                      + W_CHORUS_POST * a.in_chorus.area(x0 + sw, x0 + length) + W_BASS * a.low_bass(x0, x0 + sw)
                      + W_FADED * (a.faded(x0, x0 + sw) + W_FADED_TAIL * a.faded(x0 + sw, x0 + length))
                      + (min(1.0, PHRASE_COST[4 if round(sw / a.grid.bar_s) % 4 == 0 else 1]) if gridded else 0.0)) for sw in swaps]
            if best is not None and fixed_a + min(c for _, c in leave) >= best[0]:
                continue                                # ni con la entrada perfecta de B sería la mejor
            for e, enter in entries:
                both = max(0.0, min(length, a.duration - a.outro - x0) - max(0.0, (body_b - e) / ratio))
                fixed = fixed_a + enter + W_BODIES * max(0.0, both - (BODY_BARS * a.grid.bar_s if gridded else short_s))
                if best is not None and fixed >= best[0]:
                    continue
                pieces = max(1, round(length / 2.0))
                fixed += W_VOICES * sum(min(a.sings.mean(x0 + i * length / pieces, x0 + (i + 1) * length / pieces),
                                            b.sings.mean(e + i * length * ratio / pieces, e + (i + 1) * length * ratio / pieces))
                                        for i in range(pieces)) * length / pieces
                if structure.drops_overlap(x0, length, ratio, e, a.events, b.events):
                    fixed += W_DROPS
                for sw, cost in leave:
                    cost += (fixed + W_B_BURIED * b.in_chorus.area(e, e + sw * ratio) / ratio
                             + W_BASS * b.low_bass(e + sw * ratio, e + length * ratio) / ratio
                             + W_FADED * b.faded(e + sw * ratio, e + length * ratio + SETTLE_S) / ratio)
                    if best is None or cost < best[0] - 1e-9:
                        best = (cost, x0, e, length, sw, n)
    return best


def _best_cut(a: _Song, b: _Song, groove):
    """(coste, corte en A, entrada de B) del mejor corte."""
    earliest = min(a.full * EARLIEST, a.duration * 0.9)
    leaves = a.bars_between(earliest, a.duration) if a.grid is not None else \
        [t for t in (*(e for _, e in a.chorus), *(e for _, e in a.voice), a.duration) if earliest <= t <= a.duration]
    leaves = leaves or [a.duration]
    window = 4.0
    if a.duration - leaves[-1] > 0.5:
        leaves.append(a.duration)                       # dejarla acabar también vale (hay canciones que terminan en estribillo)
    out = min((_leave_cost(a, t) + a.phrase_cost(t) + W_FADED * a.faded(max(0.0, t - window), t), t) for t in leaves)
    limit = min(32.0, b.duration / mix_points.TRACK_SHARE)
    enters = ([0.0, *b.bars_between(0.0, limit)] if b.grid is not None else [t for t in (0.0, b.intro, groove or 0.0) if t <= limit]) or [0.0]
    into = min((_enter_cost(b, t) + W_BASS * 2 * b.low_bass(t, t + window) + W_FADED * b.faded(t, t + window)
                + (W_LINE if any(s + 0.4 < t < e - 0.4 for s, e in b.voice) else 0.0), t) for t in enters)
    return out[0] + into[0], out[1], into[1]


def _clock(t) -> str:
    return f"{int(t // 60)}:{int(t % 60):02d}"


def _why(a: _Song, b: _Song, leave_at, b_at) -> str:
    done = [k for k, (_, e) in enumerate(a.chorus, 1) if e <= leave_at + a.edge]
    notes = []
    if done and leave_at - a.chorus[done[-1] - 1][1] <= 4 * a.edge:
        notes.append(f"sale al acabar su estribillo {done[-1]} de {len(a.chorus)} ({_clock(leave_at)})")
    elif a.chorus:
        notes.append(f"sale fuera de sus estribillos ({_clock(leave_at)})")
    ahead = [s for s, _ in b.chorus if s >= b_at - 0.5]
    if any(s <= b_at + 0.5 and b_at < e - b.edge for s, e in b.chorus):
        notes.append("la que entra arranca con su estribillo")
    elif ahead:
        notes.append("la que entra llega a su estribillo " + (f"{round(ahead[0] - b_at)} s después" if ahead[0] - b_at >= 2 else "a la vez"))
    return "; ".join(notes)


def best_plan(info_a, info_b, grid_a, grid_b, ratio, bars, groove, short_s, max_ratio):
    """El mejor `TransitionPlan` estudiando las dos canciones, o None si no se conocen los estribillos de ninguna. `ratio` es el
    cambio de tempo de B (None si no se sabe) y `max_ratio` lo más que se acepta sin cortar; `groove` es el instante en que entra el
    ritmo de B (o None) y `short_s` lo que dura una mezcla que no se puede cuadrar por compases."""
    if not song_map.of(info_a) and not song_map.of(info_b):
        return None
    a, b = _Song(info_a, grid_a), _Song(info_b, grid_b)
    if not a.duration or not b.duration:
        return None
    far = ratio is not None and abs(ratio - 1.0) > max_ratio + 1e-9
    blend = None if far else _best_blend(a, b, ratio or 1.0, bars, groove, short_s)
    cut = _best_cut(a, b, groove)
    if blend is None or cut[0] + CUT_MARGIN < blend[0]:
        why = "corte limpio"
        if far:
            why += ": los tempos están demasiado lejos"
        notes = _why(a, b, cut[1], cut[2])
        return TransitionPlan(round(cut[1], 3), round(cut[2], 3), 0.0, 1.0, None, KIND_CUT, why + (f"; {notes}" if notes else ""))
    _cost, x0, e, length, swap, n = blend
    size = f"{n} compases ({mix_points.fmt_seconds(length)})" if n else mix_points.fmt_seconds(length)
    notes = _why(a, b, x0 + swap, e + swap * (ratio or 1.0))
    return TransitionPlan(round(x0, 3), round(e, 3), round(length, 3), round(ratio or 1.0, 6), round(swap, 3) if n else None, KIND_BLEND,
                          f"mezcla de {size}" + (f"; {notes}" if notes else ""))
