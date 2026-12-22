"""Elegir el momento del cambio estudiando las dos canciones (modo DJ). Lo usa `mix_planner` cuando se sabe dónde están los
estribillos de alguna de las dos (`song_map`).

Puro, sin Qt ni numpy. En vez de partir del final de la canción que suena (A), prueba todos los comienzos de compás de su segunda
mitad, con mezclas de 16, 8 y 4 compases, varias entradas de la que viene (B) y todos los cambios de graves posibles, y pone a
cada combinación un coste. Gana la más barata. Lo que encarece, de más a menos:

- que A pierda el mando en mitad de un estribillo, o justo cuando va a empezar otro (se corta el temazo);
- que B entre con su estribillo ya empezado, que se quede debajo de A o que se lo salte;
- cortar a A a mitad de una frase cantada, que B tome el mando a mitad de una suya, y que canten las dos a la vez;
- tramos sin bajo o con A ya apagada, y los dos cuerpos a la vez mucho rato;
- irse de A demasiado pronto y dejar estribillos suyos sin sonar;
- que el cambio (no solo el principio de la mezcla) no caiga en un comienzo de frase de las dos.

Las frases salen de los límites de verdad de cada canción (`_phrases`): dónde cambian el volumen o los graves, dónde entra un
estribillo o vuelve la voz. Contarlas de 8 en 8 desde el primer golpe acertaba poco más que el azar.

Los pesos van en «segundos de mezcla mala» y están ajustados con 37 canciones reales y sus letras (ver `docs/MOTOR_DJ.md`)."""
import math

from services import mix_points, song_map
from services.mix_types import KIND_BLEND, KIND_CUT, BeatGrid, TransitionPlan

STEP_S = 0.25                   # resolución de las curvas
EARLIEST = 0.6                  # A no se va antes de esta parte de la canción
LENGTHS = (16, 8, 4)            # compases de mezcla que se prueban (hasta los pedidos)
FREE_BARS = 2                   # B puede asomar en los últimos compases de un estribillo de A (solo agudos)
EDGE_BARS = 1.0                 # a menos de esto del principio de un estribillo se considera que aún no ha empezado...
END_BARS = 0.4                  # ...y a menos de esto del final, que ya ha acabado
W_INSIDE = 30.0                 # el cambio cae en pleno estribillo: que no salga a cuenta nunca
W_TEASE = 25.0                  # A se va cuando empieza (o va a empezar) otro estribillo
TEASE_BARS = 2                  # hasta aquí, entero; después baja poco a poco (el puente que lleva al estribillo ya es del estribillo)...
TEASE_FAR = 10                  # ...y a estos compases ya no cuenta
W_CHORUS_PRE, W_CHORUS_POST = 2.0, 3.0      # por segundo de estribillo de A tapado antes y después del cambio de graves
W_B_BURIED = 3.0                # por segundo de estribillo de B debajo de A
SOFT_SHARE = 0.4                # ...y si es su principio a medio gas, solo esta parte
W_B_LATE = 40.0                 # B entra con el estribillo ya empezado (peor que entrar floja: su principio de verdad nunca suena a error)
W_B_MISSED = 6.0                # estribillo de B que se salta
W_LINE = 7.0                    # el cambio parte una frase cantada de A...
LINE_FREE_S = 0.6               # ...contando desde esto de su principio o de su final
W_LINE_B = 4.0                  # B toma el mando a mitad de una frase suya (se oye media frase)
W_VOICES = 1.0                  # por segundo con las dos cantando
USUAL = 0.7                     # parte de la canción que queda por debajo de su volumen y su bajo «normales»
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
W_UNHEARD = 14.0                # por cada estribillo de A que no llega a sonar
W_SKIP = 0.08                   # por segundo de B que se salta
SKIP_FREE, W_SKIP_FAR = 40.0, 0.25          # y además esto por cada segundo que pasa de aquí
W_LATE_BEAT, BEAT_WAIT_S = 0.5, 16.0        # por segundo que B pasa sin su bajo ya sola (se miran estos segundos)
PHRASE_COST = {0: 0.0, 8: 1.0, 4: 2.0, 2: 6.0, 1: 8.0}     # 0 = un límite de verdad; lo demás, compases desde el último
PHRASE_EDGE = 0.25              # el principio de la mezcla (o de B) fuera de frase apenas se oye: cuenta esto
MARK_COST = 0.6                 # poner un límite tiene que compensar esto (1 = cambio claro de volumen o de graves)
MARK_ODD = {8: 0.0, 4: 0.15, 2: 0.6, 1: 1.0}               # y lo que se paga si la parte no mide un múltiplo de esos compases
MARK_FULL = 0.6                 # cambio de las curvas (0 a 1) que se toma como claro
MARK_MAX = 3.0                  # y lo más que puede valer un cambio (un silencio manda sobre la cuenta de compases)
GONE = 0.3                      # final de estribillo que ya no lo es: 9 dB menos que el resto
SOFT, NO_BASS = 0.1, 0.3        # principio a medio gas: 3 dB menos, o sin bajo, durante SOFT_BARS compases
SOFT_BARS = 3.5
CUT_SKIP_S = 48.0               # tras un corte se puede entrar en B hasta aquí
CUT_MARGIN = 25.0               # con tempos compatibles, un corte solo si mejora la mejor mezcla en más de esto


class _Curve:
    """Curva con medias en tiempo constante (sumas acumuladas cada `STEP_S`)."""

    def __init__(self, duration, spans=None, seconds=None):
        n = max(1, int(math.ceil(duration / STEP_S)))
        values = [0.0] * n
        for s, e, *weight in spans or ():
            for i in range(max(0, round(s / STEP_S)), min(n, round(e / STEP_S))):
                values[i] = weight[0] if weight else 1.0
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


def _even(bars) -> int:
    return next(m for m in (8, 4, 2, 1) if bars % m == 0)


def _median(values):
    return sorted(values)[len(values) // 2] if values else 0.0


def _usual(values):
    """Lo normal de una curva cuando la canción va con todo (la mediana es de un trozo flojo si tiene muchos)."""
    return sorted(values)[int(len(values) * USUAL)] if values else 0.0


class _Song:
    """Lo que hay que saber de una canción, ya preparado para preguntar deprisa. `tail` es lo que tiene que quedar de ella después
    del cambio de graves: un estribillo que llega hasta su final acaba, como tarde, donde aún cabe cambiar."""

    def __init__(self, info, grid, tail=0.0):
        self.grid = grid
        self.duration = mix_points.seconds(info, "duration") or 0.0         # 0 = aún no se sabe (canción sin analizar)
        self.full = mix_points.seconds(info, "full") or self.duration      # la duración de verdad, si `duration` va recortada
        self.intro = mix_points.seconds(info, "intro") or 0.0
        self.outro = mix_points.seconds(info, "outro") or 0.0
        found = song_map.of(info) or {"chorus": [], "voice": []}
        self.voice = found["voice"]
        st = info.get("structure") if isinstance(info.get("structure"), dict) else {}
        self.events = st.get("events")
        self.sings = _Curve(self.duration, self.voice)
        self.bass = _Curve(self.duration, seconds=st["bass"]) if st.get("bass") else None
        self.energy = _Curve(self.duration, seconds=st["energy"]) if st.get("energy") else None
        self.bass_ref, self.energy_ref = _usual(st.get("bass")), _usual(st.get("energy"))
        self.ruler = grid if grid is not None else BeatGrid(0.0, 120.0)            # sin rejilla se mide en pasos de 2 s
        self.edge = EDGE_BARS * self.ruler.bar_s
        chorus = [(s, min(e, self.full)) for s, e in _snapped(found["chorus"], grid) if s < self.duration]
        self.marks, self.costs = self._phrases(chorus), {}
        self.chorus, last = [], self.duration - tail
        if grid is not None:
            last = grid.bar_time(math.floor(grid.bar_at(last) + 1e-6))
        for (s, e), (_, sung) in zip(chorus, found["chorus"]):
            end = self._alive(s, e)
            end = end if end < e else self._on_mark(e, 1, 1, sung - 2 * LINE_FREE_S)
            if min(end, last) > s:
                self.chorus.append((self._on_mark(s, 1, 0), min(end, last)))
        self.in_chorus = _Curve(self.duration, self.chorus)
        self.hooks = [(self._full_from(s, e), e) for s, e in self.chorus]          # sin su principio a medio gas, si lo tiene
        self.in_hook = _Curve(self.duration, [*self.hooks, *((s, h, SOFT_SHARE) for (s, _), (h, _) in zip(self.chorus, self.hooks))])

    def _phrases(self, chorus) -> list:
        """Compases en que empieza una parte de la canción. De todas las formas de partirla se elige la que junta más cambios (de
        volumen, de graves, un estribillo, la voz que vuelve) con partes de 8 o de 4 compases."""
        g = self.ruler
        first, last = math.ceil(g.bar_at(0.0) - 1e-6), math.floor(g.bar_at(self.full) + 1e-6)
        count = last - first
        if count < 2:
            return [first]
        change = [0.0] * (count + 1)
        for curve, weight in ((self.energy, 2.0), (self.bass, 1.0)):
            if curve is None:
                continue

            def level(j, k, curve=curve):
                return curve.mean(max(0.0, g.bar_time(first + j)), g.bar_time(first + k))

            for k in range(1, count):
                rise = max(level(k, k + n) - level(k - n, k) for n in (2, 4))
                fall = level(k - 2, k) - max(level(k, k + 2), level(k + 2, k + 4))      # si vuelve enseguida es un parón: aún no cambia
                dip = min(level(k, k + 2), level(k - 3, k - 1)) - level(k - 1, k) if k >= 3 else 0.0     # y la parte nueva entra tras él
                change[k] += weight * max(rise, fall, 0.7 * dip) / MARK_FULL
        for t, weight in [(s, 0.7) for s, _ in chorus] + [(e, 0.5) for _, e in chorus] + [
                (after[0], 0.4) for before, after in zip(self.voice, self.voice[1:]) if after[0] - before[1] > 0.8 * g.bar_s]:
            k = round(g.bar_at(t)) - first
            if 0 < k < count:
                change[k] += weight
        best, came = [0.0] + [-math.inf] * count, [0] * (count + 1)
        for k in range(1, count + 1):
            here = min(MARK_MAX, change[k]) - MARK_COST if k < count else 0.0
            for j in range(max(0, k - 32), max(1, k - (k < count))):       # la última puede medir un compás: el silencio del final
                odd = 0.0 if self.grid is None else MARK_ODD[_even(k - j)] * (1.0 if j and k < count else 0.3)
                if best[j] + here - odd > best[k]:
                    best[k], came[k] = best[j] + here - odd, j
        marks, k = [], count
        while k:
            marks.append(first + k)
            k = came[k]
        return [first, *reversed(marks)]

    def _on_mark(self, t, before, after, low=0.0) -> float:
        """El límite de verdad que haya cerca de `t`, hasta esos compases antes o después (y no antes de `low`), o `t` si no hay."""
        bar = round(self.ruler.bar_at(t))
        close = min((m for m in self.marks if -before <= m - bar <= after and self.ruler.bar_time(m) >= min(low, t)),
                    key=lambda m: (abs(m - bar), -m), default=None)
        return t if close is None else max(0.0, self.ruler.bar_time(close))

    def _by_bars(self, s, e):
        """(lo que le falta de energía, lo que le falta de bajo) a cada compás de un estribillo, o None si no se sabe."""
        g = self.ruler
        if self.energy is None or e - s < 4 * g.bar_s:
            return None
        bars = [(g.bar_time(k), g.bar_time(k + 1)) for k in range(round(g.bar_at(s)), round(g.bar_at(e)))]
        energy = [self.energy.mean(*x) for x in bars]
        bass = [self.bass.mean(*x) for x in bars] if self.bass is not None else [0.0] * len(bars)
        loud, low = max(_median(energy), self.energy_ref), max(_median(bass), self.bass_ref)
        return [(loud - v, low - w) for v, w in zip(energy, bass)]

    def _alive(self, s, e) -> float:
        """Dónde acaba de verdad un estribillo: la letra puede durar más que la música."""
        bars = self._by_bars(s, e)
        left = len(bars or ())
        while left > 1 and bars[left - 1][0] > GONE:
            left -= 1
        return min(e, self.ruler.bar_time(round(self.ruler.bar_at(s)) + left)) if bars else e

    def _full_from(self, s, e) -> float:
        """Dónde arranca con todo un estribillo que empieza a medio gas (solo voz y un piano, por ejemplo)."""
        head = next((k for k, (quiet, thin) in enumerate(self._by_bars(s, e) or ()) if quiet <= SOFT and thin <= NO_BASS), 0)
        return self._on_mark(self.ruler.bar_time(round(self.ruler.bar_at(s)) + head), 2, 2) if head >= SOFT_BARS else s

    def phrase_cost(self, t) -> float:
        """Lo que cuesta cambiar en `t`: nada en un límite de verdad, y más cuanto peor cuadre con la frase que empezó en el último."""
        bar = round(self.ruler.bar_at(t))
        if bar not in self.costs:
            since = min((bar - m for m in self.marks if m <= bar), default=1)
            self.costs[bar] = PHRASE_COST[0 if not since else _even(since) if self.grid is not None else 4]
        return self.costs[bar]

    def cuts_line(self, t, weight=W_LINE) -> float:
        """Lo que cuesta partir una frase cantada en `t`: poco si está empezando (la sílaba de antes del compás) o ya acaba."""
        inside = max((min(t - s, e - t) for s, e in self.voice if s < t < e), default=0.0)
        return weight * min(1.0, max(0.0, inside - LINE_FREE_S) / LINE_FREE_S)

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
    bar = a.ruler.bar_s
    coming = [(s - t) / bar for s, _ in a.chorus if s >= t - a.edge]
    if coming:
        cost += W_TEASE * min(1.0, max(0.0, (TEASE_FAR - min(coming)) / (TEASE_FAR - TEASE_BARS)))
    for s, e in a.chorus:
        if s + a.edge < t < e - END_BARS * bar:
            cost += W_INSIDE
        elif s >= t - a.edge:
            cost += W_UNHEARD
    return cost + a.cuts_line(t)


def _enter_cost(b: _Song, t: float) -> float:
    """Lo que cuesta que B empiece a sonar desde su instante `t`."""
    cost = W_SKIP * t + W_SKIP_FAR * max(0.0, t - SKIP_FREE)
    for s, e in b.hooks:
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
        wanted += [b.ruler.bar_time(m) - length * ratio / 2 for m in b.marks]
        return sorted({round(max(0.0, t), 3) for t in wanted if t <= limit})
    first = math.ceil(b.grid.bar_at(0.0) - 1e-6)
    bars = {max(first, round(b.grid.bar_at(t))) for t in wanted}
    span = round(length * ratio / b.grid.bar_s)             # y las que dejan un límite de verdad de B en el cambio de graves
    bars |= {m - k for m in b.marks for k in range(max(1, span // 4), span + 1) if first <= m - k}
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
            starts, swaps = a.bars_between(earliest, latest), [k * a.grid.bar_s for k in range(max(1, n // 4), n + 1)]
        else:
            starts = [t for t in {latest, *(e for _, e in a.chorus), *(e for _, e in a.voice),
                                  *(a.ruler.bar_time(m) - length / 2 for m in a.marks)} if earliest <= t <= latest]
            swaps = [length / 2]
        entries = []
        for e in _entries(b, groove, length, ratio, b.duration / 2):
            end = e + length * ratio
            if end + 1.0 <= b.duration:
                entries.append((e, _enter_cost(b, e) + PHRASE_EDGE * b.phrase_cost(e) + W_LATE_BEAT * b.low_bass(end, end + BEAT_WAIT_S),
                                [(W_B_BURIED * b.in_hook.area(e, e + sw * ratio) + W_BASS * b.low_bass(e + sw * ratio, end)
                                  + W_FADED * b.faded(e + sw * ratio, end + SETTLE_S)) / ratio + b.phrase_cost(e + sw * ratio)
                                 + b.cuts_line(e + sw * ratio, W_LINE_B) for sw in swaps]))
        shorter = W_SHORTER * math.log2(max(1.0, bars / n)) if n else 0.0
        free = FREE_BARS * a.grid.bar_s if gridded else 2.0
        for x0 in starts:
            fixed_a = shorter + PHRASE_EDGE * a.phrase_cost(x0)
            leave = [(sw, _leave_cost(a, x0 + sw) + W_CHORUS_PRE * max(0.0, a.in_chorus.area(x0, x0 + sw) - free)
                      + W_CHORUS_POST * a.in_chorus.area(x0 + sw, x0 + length) + W_BASS * a.low_bass(x0, x0 + sw)
                      + W_FADED * (a.faded(x0, x0 + sw) + W_FADED_TAIL * a.faded(x0 + sw, x0 + length))
                      + a.phrase_cost(x0 + sw)) for sw in swaps]
            if best is not None and fixed_a + min(c for _, c in leave) >= best[0]:
                continue                                # ni con la entrada perfecta de B sería la mejor
            for e, enter, takes in entries:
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
                for (sw, cost), take in zip(leave, takes):
                    cost += fixed + take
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
    limit = min(CUT_SKIP_S, b.duration / mix_points.TRACK_SHARE)
    enters = ([0.0, *b.bars_between(0.0, limit)] if b.grid is not None else [t for t in (0.0, b.intro, groove or 0.0) if t <= limit]) or [0.0]
    into = min((_enter_cost(b, t) + b.phrase_cost(t) + W_BASS * 2 * b.low_bass(t, t + window) + W_FADED * b.faded(t, t + window)
                + W_LATE_BEAT * b.low_bass(t + window, t + window + BEAT_WAIT_S)
                + b.cuts_line(t), t) for t in enters)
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
    a, b = _Song(info_a, grid_a, 0.0 if grid_a is not None and grid_b is not None else short_s / 2), _Song(info_b, grid_b)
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
