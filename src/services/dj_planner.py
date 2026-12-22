"""Orden inteligente de las canciones del modo DJ.

Como hace un DJ, primero se decide **qué nivel de energía toca** en ese momento de la sesión (la curva de fiesta: calentar,
subir, pico, respiro y volver a subir) y se buscan las canciones de ese nivel (±0,2 de su posición de energía) que **se puedan
mezclar** con la anterior: que `mix_planner` no corte por tempo (como mucho ±8 %, contando la mitad y el doble como el mismo
ritmo; con un tempo desconocido también se mezcla) y de otro artista. Si no hay ninguna, se van aceptando peores, por escalones
(ver `_TIER_OF`): la ventana de energía ensanchada a ±0,35 antes que un salto de tempo imposible; un corte por tempo con otro
artista antes que repetir artista; y, al final, la mejor de todas (si hay que cortar, la de menor salto de tempo). Dentro de un
escalón, la siguiente se elige por, cada una de 0 a 1 (0,5 si no se sabe):
  * ritmo (BPM): 1 si los tempos difieren menos de un 3 % (la mitad o el doble cuentan como el mismo), 0 si más de un 12 %;
  * tono: la compatibilidad en la rueda Camelot (ver `camelot.score`), atenuada si el tono es poco fiable;
  * género: el mismo género suma, otro resta un poco;
  * energía: lo cerca que está de lo que toca, y un pequeño castigo a los saltos bruscos respecto a la que suena.
Además se evita repetir el artista seguido, y un poco de azar hace que cada sesión salga distinta.
(Si la energía fuera un sumando más, ganarían siempre las que encajan en ritmo y tono aunque estén fuera de sitio en la curva.)

La energía se compara por **posición**, no en valor: cada canción pasa a un percentil entre las de la sesión (la más suave es 0 y
la más fuerte es 1), y cada puesto de la sesión pide el percentil que le toca según la propia curva (el puesto más tranquilo de la
curva pide la canción más suave, el del pico pide la más fuerte). Así da igual cómo estén de comprimidos los másteres de tu música,
y la curva se reparte igual que la energía de las canciones: si no, los picos agotarían las canciones fuertes y al final solo
quedarían las sobras. Cuando la sesión usa todas las canciones de la lista, además, esas posiciones se recalculan en cada paso con lo
que queda (los puestos que faltan frente a las canciones que faltan): así lo que se va gastando no deja al final solo sobras.

Primero es un algoritmo voraz (la mejor siguiente en cada paso), que se mete en callejones sin salida: las canciones fuertes
quedan para el final y, si sus tempos no casan entre sí, cada salto es un corte. Por eso después hay un **repaso** (`_polish`): prueba
a intercambiar canciones, dar la vuelta a tramos o mover bloques, y se queda con lo que baja el coste: cortes por tempo, mezclas que
`transition_scorer` descartaría (el motor las cambia por un corte), la nota que les pone a las demás, artista repetido, género y lo
lejos que queda cada canción de la energía que pide su puesto. Así salen «familias de tempo» (rampas suaves de 85 a 110 BPM, por
ejemplo) sin romper la curva. El coste de `mix_study` no entra a propósito: en 411 parejas reales, el 96 % de lo que varía es «lo que
cuesta salir de A» más «lo que cuesta entrar en B», y eso se paga igual en cualquier orden que use todas las canciones.

Para que una biblioteca enorme se ordene en una fracción de segundo (se hace en el hilo de la interfaz): en cada paso se mira
solo una muestra al azar de las canciones que quedan, solo se ordenan las primeras 400 (el resto va detrás, al azar), el repaso
tiene un tope de intentos y la curva de energía se repite cada 80 canciones, que es más o menos una noche, en vez de estirarse
por toda la biblioteca. Sin Qt ni numpy: son listas de datos."""
import bisect
import functools
import math
import random
import re
import unicodedata
from collections import namedtuple

from services import camelot, mix_planner
from services.mix_types import KIND_BLEND, TransitionPlan

# ref es lo que se devuelve ordenado (la ficha de la canción); el resto son los datos con los que se decide el orden. `grid`: la
# confianza de su rejilla de golpes (0 si no tiene una que valga: no se le pueden cuadrar los golpes; None si no se sabe)
Track = namedtuple("Track", "ref bpm tone tone_conf energy genre artist grid", defaults=(None,))

# Curva de energía de una sesión de fiesta (progreso 0 a 1, energía 0 a 1): calentar, subir, pico, respiro y volver a subir
PARTY_CURVE = ((0.0, 0.30), (0.12, 0.45), (0.35, 0.75), (0.55, 0.92), (0.70, 0.60), (0.82, 0.85), (1.0, 0.95))

W_ENERGY, W_BPM, W_KEY, W_GENRE = 0.20, 0.35, 0.30, 0.10
ENERGY_WINDOW = 0.2             # diferencia de posición de energía (0 a 1) que todavía cuenta como «el nivel que toca»
NOISE = 0.30                    # azar que se suma a cada puntuación (el repaso final ya corrige lo que estropee)
NEUTRAL = 0.5                   # lo que vale una medida que no se conoce
BPM_GOOD, BPM_BAD = 0.03, 0.12  # diferencia de tempo (en proporción) que vale 1 y la que vale 0
KEY_CONFIDENT = 0.6             # con esta confianza el tono pesa entero; con menos, se acerca a lo neutro
JUMP_FREE = 0.25                # saltos de energía que no se castigan
OTHER_GENRE = 0.3
SAME_ARTIST_NOW, SAME_ARTIST_RECENT = 0.5, 0.15
RECENT_ARTISTS = 3
SAMPLE_BUDGET = 60000           # puntuaciones máximas por paso aproximadas: el tamaño de la muestra baja si hay muchas canciones
MIN_SAMPLE, MAX_SAMPLE = 40, 150
PLAN_LIMIT = 400                # canciones que se ordenan; las demás van detrás, al azar
CURVE_SONGS = 80                # canciones que dura una vuelta de la curva de energía (una sesión: unas 4 horas)
WIDE_WINDOW = 0.35              # hasta dónde se ensancha el nivel de energía para encontrar una que se pueda mezclar
# escalón de cada candidata según (nivel de energía: 0 en la ventana, 1 en la ancha, 2 fuera; se puede mezclar; repite artista);
# gana la mejor del escalón más bajo que tenga alguna, y lo que no está en la tabla va al último (la mejor de todas)
_TIER_OF = {(0, True, False): 0, (1, True, False): 1, (0, False, False): 2, (0, True, True): 3, (0, False, True): 4,
            (1, True, True): 5}
_TIERS = 7
JUMP_PENALTY = 0.5              # si hay que cortar por tempo, castigo por cada unidad de salto (en logaritmo): mejor uno pequeño
# repaso (`_polish`): coste de cada salto y de cada puesto. Un corte por tempo; una mezcla que `transition_scorer` descartaría (el
# motor la cambia por un corte); la nota que ese mismo puntuador le pone a la mezcla (tempo, tono, rejillas, energía); mezclar sin
# saber el tempo de alguna; repetir artista; otro género. Y la energía fuera de su sitio más allá del margen, al cuadrado: mejor
# muchas un poco fuera que una muy fuera
COST_CUT, COST_DISCARD, COST_NOTE, COST_BLIND, COST_REPEAT, COST_GENRE = 8.0, 5.0, 2.0, 1.5, 5.0, 0.2
COST_KEY, COST_CUT_KEY = 2.0, 0.4    # tonos que chocan: en una mezcla, y en un corte (casi no coinciden: poco)
COST_ENERGY, ENERGY_SLACK = 30.0, 0.1
COST_NOISE = 0.3                # azar que se suma a cada pareja, para que cada sesión salga distinta
SCORED_MIX_S = 10.0             # duración de la mezcla que se puntúa (lo que se descarta no depende de ella)
POLISH_TRIES, POLISH_BUDGET = 400, 8000     # intentos por canción y tope
NEAR_SWAP, BLOCK = 20, 10      # largo de los tramos a los que se da la vuelta y de los bloques que cambian de sitio
HEAT = 3.0                      # al principio se aceptan cambios algo peores (menos si hay pocos intentos por canción): ver `_polish`
_LN2 = math.log(2.0)
# cambio de tempo (en logaritmo, ver `tempo_step`) que `mix_planner` todavía mezcla: su ±8 % aplicado a la que entra
_STEP_UP, _STEP_DOWN = math.log(1.0 + mix_planner.MAX_TEMPO_CHANGE), -math.log(1.0 - mix_planner.MAX_TEMPO_CHANGE)


def curve_progress(index: int, total: int) -> float:
    """Punto de la curva (0 a 1) que le toca a la canción número `index` de una sesión de `total`: la sesión entera si es de
    hasta 120 canciones, y si es más larga la curva da una vuelta cada 80."""
    span = max(1, total if total <= CURVE_SONGS * 3 // 2 else CURVE_SONGS)
    return (index % span) / max(1, span - 1)


def target_ranks(start_index: int, positions: int, total: int) -> list:
    """Para cada uno de los `positions` puestos que se van a rellenar (desde el `start_index` de una sesión de `total`), qué
    posición de energía (0 a 1) pide: la de ese puesto entre todos los puestos según la curva. Es la curva, pero medida en
    posiciones, para que pida la misma proporción de canciones suaves y fuertes que hay."""
    values = [target_energy(curve_progress(start_index + i, total)) for i in range(positions)]
    result = [0.5] * positions
    for place, index in enumerate(sorted(range(positions), key=values.__getitem__)):
        result[index] = (place + 0.5) / positions
    return result


def target_energy(progress: float, curve=PARTY_CURVE) -> float:
    """Energía que toca en ese punto de la sesión (progreso de 0 a 1), interpolando entre los puntos de la curva."""
    progress = min(1.0, max(0.0, progress))
    for (x0, y0), (x1, y1) in zip(curve, curve[1:]):
        if progress <= x1:
            return y0 + (y1 - y0) * (progress - x0) / (x1 - x0) if x1 > x0 else y1
    return curve[-1][1]


def energy_ranker(values):
    """Función que pasa una energía a su posición (0 a 1) entre `values`. Con menos de 5 valores no hay posiciones que valgan:
    la energía se deja como está."""
    ordered = sorted(v for v in values if v is not None)
    if len(ordered) < 5:
        return lambda value: None if value is None else min(1.0, max(0.0, value))
    size = len(ordered)

    def rank(value):
        if value is None:
            return None
        return (bisect.bisect_left(ordered, value) + bisect.bisect_right(ordered, value)) / (2.0 * size)
    return rank


def _percentile(ordered, value):
    """Posición (0 a 1) de `value` entre los valores de `ordered` (una lista ya ordenada); 0,5 si no hay ninguno."""
    if value is None:
        return None
    if not ordered:
        return 0.5
    return (bisect.bisect_left(ordered, value) + bisect.bisect_right(ordered, value)) / (2.0 * len(ordered))


def _clean(track: Track) -> Track:
    """La misma ficha con el tempo y la energía a None si no son números finitos (por si llegan estropeados del análisis)."""
    bpm = track.bpm if isinstance(track.bpm, (int, float)) and math.isfinite(track.bpm) and track.bpm > 0 else None
    energy = track.energy if isinstance(track.energy, (int, float)) and math.isfinite(track.energy) else None
    return track if (bpm is track.bpm and energy is track.energy) else track._replace(bpm=bpm, energy=energy)


def tempo_step(a, b):
    """Cambio de tempo de `a` a `b` en logaritmo (con signo: positivo si `b` es más rápida), contando la mitad y el doble de
    `b` como su mismo ritmo (igual que `mix_planner.tempo_ratio`), o None si falta alguno."""
    if not a or not b or a <= 0 or b <= 0:
        return None
    step = math.log(b / a)
    return min((step, step - _LN2, step + _LN2), key=abs)


def _fit_of_step(step) -> float:
    if step is None:
        return NEUTRAL
    return min(1.0, max(0.0, 1.0 - (abs(step) - BPM_GOOD) / (BPM_BAD - BPM_GOOD)))


def bpm_fit(a, b) -> float:
    """1 si los tempos casi coinciden (contando la mitad y el doble), 0 si están a más de un 12 %, 0,5 si falta alguno."""
    return _fit_of_step(tempo_step(a, b))


def mixable(a, b) -> bool:
    """Si `mix_planner` mezclaría estos dos tempos (cambio de ±8 % como mucho, con la mitad y el doble) en vez de cortar.
    Con algún tempo desconocido, sí (el planificador de mezclas mezcla sin igualar el ritmo)."""
    step = tempo_step(a, b)
    return step is None or -_STEP_UP <= step <= _STEP_DOWN


_tone_score = functools.lru_cache(maxsize=4096)(camelot.score)       # se pregunta miles de veces por los mismos pares de tonos


def key_fit(a: Track, b: Track) -> float:
    """Compatibilidad de tonos (rueda Camelot) llevada hacia lo neutro si alguno de los dos tonos es poco fiable."""
    if not a.tone or not b.tone:
        return NEUTRAL
    trust = min(1.0, min(a.tone_conf or 0.0, b.tone_conf or 0.0) / KEY_CONFIDENT)
    return NEUTRAL + (_tone_score(a.tone, b.tone) - NEUTRAL) * trust


# Familias de género canónicas para el modo DJ profesional
GENRE_HOUSE = "house"
GENRE_REGGAETON = "reggaeton"
GENRE_HIPHOP = "hiphop"
GENRE_EDM = "edm"
GENRE_POP = "pop"

_GENRE_PATTERNS = (
    (re.compile(r"\b(?:house|techno|tech\s*house|deep\s*house|minimal|afro\s*house|acid|melodic\s*techno)\b", re.I), GENRE_HOUSE),
    (re.compile(r"\b(?:reggaet[oó]n|dembow|perreo|urbano|latin\s*urban|moombahton)\b", re.I), GENRE_REGGAETON),
    (re.compile(r"\b(?:hip[-\s]?hop|rap|trap|boom\s*bap|drill|r&b|lo-?fi\s*hip\s*hop)\b", re.I), GENRE_HIPHOP),
    (re.compile(r"\b(?:edm|electro|big\s*room|festival|future\s*bass|dubstep|hardstyle|trance|dnb|drum\s*and\s*bass)\b", re.I), GENRE_EDM),
    (re.compile(r"\b(?:pop|latin\s*pop|dance\s*pop|synthpop|indie\s*pop|comercial)\b", re.I), GENRE_POP),
)


def classify_genre(text, bpm=None) -> str:
    """Clasifica el género (y opcionalmente tempo) en una familia canónica de DJ profesional."""
    if not text or not str(text).strip():
        return ""
    name = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    for pattern, family in _GENRE_PATTERNS:
        if pattern.search(name):
            return family
    if bpm and isinstance(bpm, (int, float)) and bpm > 0:
        if 120 <= bpm <= 132:
            return GENRE_HOUSE
        elif 85 <= bpm <= 102:
            return GENRE_REGGAETON
        elif 70 <= bpm <= 84 or 138 <= bpm <= 165:
            return GENRE_HIPHOP
    return ""


@functools.lru_cache(maxsize=4096)
def _genre(text) -> str:
    return str(text or "").lower().replace("/", ";").replace(",", ";").split(";")[0].strip()


@functools.lru_cache(maxsize=4096)
def genre_fit(a, b) -> float:
    ga, gb = _genre(a), _genre(b)
    if not ga or not gb:
        return NEUTRAL
    if ga == gb:
        return 1.0
    fam_a, fam_b = classify_genre(ga), classify_genre(gb)
    if fam_a and fam_b and fam_a == fam_b:
        return 0.85
    return OTHER_GENRE


def track_from(ref, info: dict, bpm=None) -> Track:
    """La ficha para el orden a partir de la del análisis (o de la que recibe `mix_planner`). `bpm`: el puesto a mano, si lo hay."""
    grid = info.get("beatgrid")
    return Track(ref, bpm or info.get("bpm"), info.get("tone") or None, info.get("tone_conf") or 0.0,
                 info.get("energy") if info.get("loudness_db") is not None else None, info.get("genre") or "", info.get("artist") or "",
                 None if "beatgrid" not in info else grid.confidence if grid is not None else 0.0)


def _artist(text) -> str:
    return str(text or "").strip().lower()


def _score(previous, candidate, target, rank, recent, rng, step=None) -> float:
    energy = rank(candidate.energy)
    if energy is None:
        energy_fit = NEUTRAL
    else:
        fit = 1.0 - min(1.0, abs(energy - target) / 0.5)
        before = rank(previous.energy) if previous is not None else None
        if before is None:
            energy_fit = fit
        else:
            smooth = 1.0 - min(1.0, max(0.0, abs(energy - before) - JUMP_FREE) / 0.5)
            energy_fit = 0.7 * fit + 0.3 * smooth
    if previous is None:                        # la primera de la sesión: solo cuenta lo tranquila que arranca
        return energy_fit + rng.random() * NOISE
    score = (W_ENERGY * energy_fit + W_BPM * _fit_of_step(step) + W_KEY * key_fit(previous, candidate)
             + W_GENRE * genre_fit(previous.genre, candidate.genre))
    artist = _artist(candidate.artist)
    if artist:
        if recent and artist == recent[-1]:
            score -= SAME_ARTIST_NOW
        elif artist in recent:
            score -= SAME_ARTIST_RECENT
    return score + rng.random() * NOISE


def _tier(distance, ok, repeated) -> int:
    """Escalón (0 el mejor) de una candidata: lo lejos que está de la energía que toca, si se puede mezclar y si repite artista."""
    band = 0 if distance <= ENERGY_WINDOW else 1 if distance <= WIDE_WINDOW else 2
    return _TIER_OF.get((band, ok, repeated), _TIERS - 1)


def plan(tracks, previous=None, start_index: int = 0, total: int = None, rng=None, energy_pool=None,
         limit: int = PLAN_LIMIT) -> list:
    """Las canciones de `tracks` (lista de `Track`) en el orden en que conviene que suenen.

    `previous`: la que suena ahora (la primera de las nuevas se elige pensando en ella). `start_index` y `total`: dónde cae la
    primera de estas en toda la sesión y cuántas canciones tiene (para saber en qué punto de la curva de energía va). `rng`:
    un `random.Random` (con semilla, para que el resultado se repita). `energy_pool`: las canciones con las que se calcula la
    posición de cada energía cuando solo se ordena una parte de una lista más larga (por defecto, `tracks`; si se ordenan
    todas, la posición se calcula en cada paso con las que quedan y esto no se usa). `limit`: cuántas se ordenan (las demás
    van detrás, al azar)."""
    remaining = [_clean(t) for t in tracks]
    if not remaining:
        return []
    if previous is not None:
        previous = _clean(previous)
    rng = rng or random.Random()
    total = max(total or 0, start_index + len(remaining))
    positions = min(len(remaining), limit)
    raw = [target_energy(curve_progress(start_index + i, total)) for i in range(positions)]
    # Si se van a ordenar todas, las posiciones se recalculan en cada paso con lo que queda; si solo se ordena una parte de una
    # lista más larga (nunca se agotan), valen las del principio.
    dynamic = len(remaining) <= limit and sum(t.energy is not None for t in remaining) >= 5
    pool_rank = energy_ranker([t.energy for t in (energy_pool if energy_pool is not None and not dynamic else remaining)])
    wanted = target_ranks(start_index, positions, total)           # la energía que pide cada puesto, como posición 0 a 1
    if dynamic:
        energies = sorted(t.energy for t in remaining if t.energy is not None)
        targets = sorted(raw)
    else:
        rank = pool_rank
    ordered = []
    current = previous
    recent = [_artist(previous.artist)] if previous is not None else []         # «» = artista desconocido (no cuenta como repetido)
    while remaining and len(ordered) < limit:
        step = len(ordered)
        if dynamic:
            rank = lambda value, pool=energies: _percentile(pool, value)          # noqa: E731
            target = _percentile(targets, raw[step])
        else:
            target = wanted[step]
        count = len(remaining)
        size = count if count <= MIN_SAMPLE else max(MIN_SAMPLE, min(MAX_SAMPLE, SAMPLE_BUDGET // count))
        indexes = range(count) if size >= count else rng.sample(range(count), size)
        # la mejor de cada escalón (ver `_tier`); gana la del escalón más bajo que tenga alguna
        tier_best, tier_score = [-1] * _TIERS, [-1e9] * _TIERS
        last_artist = recent[-1] if recent else ""
        for i in indexes:
            candidate = remaining[i]
            change = tempo_step(current.bpm, candidate.bpm) if current is not None else None
            score = _score(current, candidate, target, rank, recent, rng, change)
            energy = rank(candidate.energy)
            distance = 0.0 if energy is None else abs(energy - target)
            artist = _artist(candidate.artist)
            repeated = bool(artist and artist == last_artist)
            ok = change is None or -_STEP_UP <= change <= _STEP_DOWN
            tier = _tier(distance, ok, repeated)
            if not ok:
                score -= JUMP_PENALTY * abs(change)      # si hay que cortar, mejor un salto pequeño
            if score > tier_score[tier]:
                tier_best[tier], tier_score[tier] = i, score
        best = next(i for i in tier_best if i >= 0)
        chosen = remaining[best]
        remaining[best] = remaining[-1]
        remaining.pop()
        ordered.append(chosen)
        if dynamic:
            del targets[bisect.bisect_left(targets, raw[step])]
            if chosen.energy is not None:
                del energies[bisect.bisect_left(energies, chosen.energy)]
        current = chosen
        recent = (recent + [_artist(chosen.artist)])[-RECENT_ARTISTS:]
    ordered = _polish(ordered, previous, wanted, pool_rank, rng)
    rng.shuffle(remaining)
    return ordered + remaining


def _sheet(t: Track) -> dict:
    """Lo que mira de una canción `transition_scorer.score_plan`: sin saber si tiene rejilla, se supone que sí; y que la mezcla cabe."""
    return {"duration_s": 60.0 * SCORED_MIX_S, "tone": t.tone, "tone_conf": t.tone_conf, "energy": t.energy,
            "beat_bpm": 1.0, "beat_conf": 1.0 if t.grid is None else t.grid}


def pair_note(a: Track, b: Track) -> dict:
    """Lo que `transition_scorer.score_plan` dirá de la mezcla de `a` a `b`, antes de planificarla. No depende del momento que elija
    `mix_study`, solo de las dos canciones, así que cuesta microsegundos en vez de milisegundos."""
    from services import transition_scorer               # aquí: al importar el planificador no hace falta
    ratio = mix_planner.tempo_ratio(a.bpm, b.bpm) or 1.0
    return transition_scorer.score_plan(_sheet(a), _sheet(b), TransitionPlan(0.0, 0.0, SCORED_MIX_S, ratio, None, KIND_BLEND, ""))


def _link_cost(a: Track, b: Track) -> float:
    """Lo que cuesta que `a` y `b` vayan seguidas (ver las constantes COST_*), en el peor de los dos sentidos: apenas cambia de uno a
    otro, y así dar la vuelta a un tramo del orden solo toca los dos saltos de sus puntas."""
    step = tempo_step(a.bpm, b.bpm)
    if step is not None and abs(step) > min(_STEP_UP, _STEP_DOWN):
        cost = COST_CUT + COST_CUT_KEY * (1.0 - key_fit(a, b))
    else:
        found = pair_note(a, b) if step is None or step < 0 else pair_note(b, a)
        cost = COST_KEY * (1.0 - key_fit(a, b)) + COST_NOTE * (1.0 - found["score"])
        if found["verdict"] == "descartar":
            cost += COST_DISCARD
        if step is None:
            cost += COST_BLIND
    artist, ga, gb = _artist(a.artist), _genre(a.genre), _genre(b.genre)
    if artist and artist == _artist(b.artist):
        cost += COST_REPEAT
    return cost + (COST_GENRE if ga and gb and ga != gb else 0.0)


def _polish(ordered, previous, wanted, rank, rng) -> list:
    """Repaso del orden voraz: prueba a intercambiar canciones, dar la vuelta a tramos y cambiar bloques de sitio. Se queda con el
    cambio si el coste baja y, al principio, a veces aunque suba un poco (recocido): así se sale de los callejones, como una familia
    de tempo partida en dos. Devuelve el mejor orden que ha visto. El coste de cada salto, en `_link_cost`; el de cada puesto, lo
    lejos que queda su energía de la que pide la curva, con un margen libre."""
    n = len(ordered)
    if n < 3:
        return ordered
    items = list(ordered) + ([previous] if previous is not None else [])       # la que suena (si la hay) no se mueve
    ranks = [rank(t.energy) for t in ordered]
    links, spots = {}, {}

    def link(a, b):
        """Coste del salto entre dos canciones (-1: no hay ninguna, es el principio o el final de la lista)."""
        if a < 0 or b < 0:
            return 0.0
        key = (a, b) if a < b else (b, a)
        cost = links.get(key)
        if cost is None:
            cost = _link_cost(items[a], items[b]) + COST_NOISE * rng.random()
            if key[1] == n and _artist(items[a].artist) == _artist(items[b].artist) != "":
                cost += COST_REPEAT              # detrás de la que ya suena se nota más: es lo próximo que se oye
            links[key] = cost
        return cost

    def spot(place, item):
        cost = spots.get((place, item))
        if cost is None:
            off = 0.0 if ranks[item] is None else max(0.0, abs(ranks[item] - wanted[place]) - ENERGY_SLACK)
            cost = spots[place, item] = COST_ENERGY * off * off
        return cost

    # la lista lleva un puesto de más por cada lado (la que suena, si la hay, y nada al final): seq[k] ocupa el puesto k - 1
    seq = [n if previous is not None else -1, *range(n), -1]
    best, now, lowest = seq[:], 0.0, 0.0
    tries = min(POLISH_TRIES * n, POLISH_BUDGET)
    hot = HEAT * tries / (POLISH_TRIES * n)
    for turn in range(tries):
        i, move = rng.randint(1, n), rng.random()
        if move < 0.3:                           # intercambiar dos cualesquiera
            j = rng.randint(1, n)
            if j < i:
                i, j = j, i
            if j - i < 2:
                continue
            a, b = seq[i], seq[j]
            change = (link(seq[i - 1], b) + link(b, seq[i + 1]) + link(seq[j - 1], a) + link(a, seq[j + 1])
                      - link(seq[i - 1], a) - link(a, seq[i + 1]) - link(seq[j - 1], b) - link(b, seq[j + 1])
                      + spot(i - 1, b) + spot(j - 1, a) - spot(i - 1, a) - spot(j - 1, b))
            new = None
        else:
            if move < 0.65:                      # dar la vuelta a un tramo
                j = min(n, i + rng.randint(1, NEAR_SWAP))
                old = seq[i:j + 1]
                new = old[::-1]
                change = 0.0
            else:                                # un bloque adelanta unos puestos (o, visto al revés, el de al lado los atrasa)
                k = i + rng.randint(1, BLOCK)    # primer puesto del segundo bloque
                j = min(n, k + rng.randint(0, NEAR_SWAP))
                if j < k:
                    continue
                old = seq[i:j + 1]
                new = seq[k:j + 1] + seq[i:k]
                change = link(seq[j], seq[i]) - link(seq[k - 1], seq[k])
            if j <= i:
                continue
            change += link(seq[i - 1], new[0]) + link(new[-1], seq[j + 1]) - link(seq[i - 1], old[0]) - link(old[-1], seq[j + 1])
            for place, (x, y) in enumerate(zip(new, old), i - 1):
                change += spot(place, x) - spot(place, y)
        if change > 1e-12 and rng.random() >= math.exp(-change / (hot * (1.0 - turn / tries) ** 2 + 1e-9)):
            continue
        if new is None:
            seq[i], seq[j] = b, a
        else:
            seq[i:j + 1] = new
        now += change
        if now < lowest - 1e-9:
            lowest, best = now, seq[:]
    return [ordered[k] for k in best[1:-1]]


RETARGET_SHIFT = 0.30           # «más / menos energía»: cuánto se mueve la posición de energía pedida respecto a la que suena
RETARGET_RAMP = 3               # canciones en las que se llega a esa energía (subida o bajada gradual, no de golpe)
RETARGET_HORIZON = 12           # canciones que se reordenan (unos 40 minutos); las demás siguen en el orden que tenían
RETARGET_WEIGHT = 0.6           # peso extra de la energía pedida (si no, el azar de `_score` la tapa dentro del mismo escalón)


def retarget(tracks, current, direction: int, rng=None, horizon: int = RETARGET_HORIZON, shift: float = RETARGET_SHIFT,
             ramp: int = RETARGET_RAMP) -> list:
    """«Más energía» (`direction` > 0) o «menos energía» (< 0) en plena sesión: las canciones de `tracks` (lo que queda, lista de
    `Track`, en el orden de ahora) reordenadas para que las próximas `horizon` suban (o bajen) de energía respecto a `current`
    (la que suena, o la que ya está preparada para sonar después y no se puede cambiar).

    La energía que se pide sale de la posición de `current` entre todas (la que suena y las que quedan): se desplaza `shift`
    hacia arriba o hacia abajo y se llega a ella en `ramp` canciones; luego se mantiene. Cada puesto se elige como en `plan`
    (los mismos escalones: primero las que se pueden mezclar sin cortar por tempo y de otro artista, y entre ellas por tempo,
    tono, género y energía), con dos cambios para que lo pedido se note: la energía pesa `RETARGET_WEIGHT` más, y una canción
    que va al revés (más suave que la actual cuando se pide más) no entra en el primer escalón. Aquí no se pasa el repaso de `plan` (`_polish`): cambia energía por tono y aquí lo que se ha pedido
    es la energía; los escalones ya evitan los cortes por tempo mientras haya alguna que se pueda mezclar. Las canciones sin
    energía conocida van detrás de las que sí la tienen (no se sabe si suben o bajan). Lo que no entra en las `horizon`
    primeras se queda en su orden de antes, detrás. Con `direction` 0, sin canciones o sin `current`, devuelve la lista tal
    cual (copia). No cambia nada de `plan`: es una función aparte."""
    remaining = [_clean(t) for t in tracks]
    if not remaining or not direction or current is None:
        return list(tracks)
    current = _clean(current)
    rng = rng or random.Random()
    sign = 1 if direction > 0 else -1
    rank = energy_ranker([current.energy] + [t.energy for t in remaining])
    start = rank(current.energy)
    if start is None:
        start = NEUTRAL
    goal = min(1.0, max(0.0, start + sign * shift))
    count = min(len(remaining), max(1, int(horizon)))
    steps = max(1, int(ramp))
    wanted = [start + (goal - start) * min(1.0, (i + 1) / steps) for i in range(count)]
    order = {id(t): i for i, t in enumerate(remaining)}        # para devolver el resto en su orden de antes
    pool = list(remaining)
    ordered = []
    previous = current
    recent = [_artist(current.artist)]
    for target in wanted:
        tier_best, tier_score = [-1] * _TIERS, [-1e9] * _TIERS
        last_artist = recent[-1] if recent else ""
        for i, candidate in enumerate(pool):
            change = tempo_step(previous.bpm, candidate.bpm)
            score = _score(previous, candidate, target, rank, recent, rng, change)
            energy = rank(candidate.energy)
            if energy is None:
                distance = WIDE_WINDOW + 0.01
            else:
                distance = abs(energy - target)
                if sign * (energy - start) < 0:          # va al revés de lo pedido: como mucho, en la ventana ancha
                    distance = max(distance, ENERGY_WINDOW + 0.001)
                score += RETARGET_WEIGHT * (1.0 - min(1.0, distance / 0.5))
            artist = _artist(candidate.artist)
            ok = change is None or -_STEP_UP <= change <= _STEP_DOWN
            tier = _tier(distance, ok, bool(artist and artist == last_artist))
            if not ok:
                score -= JUMP_PENALTY * abs(change)
            if score > tier_score[tier]:
                tier_best[tier], tier_score[tier] = i, score
        best = next(i for i in tier_best if i >= 0)
        chosen = pool.pop(best)
        ordered.append(chosen)
        previous = chosen
        recent = (recent + [_artist(chosen.artist)])[-RECENT_ARTISTS:]
    pool.sort(key=lambda t: order[id(t)])
    return ordered + pool


def transition_quality(ordered, previous=None) -> dict:
    """Cómo encajan de media los saltos de una lista: {«bpm», «key», «genre»} entre 0 y 1 (sirve para medir si un orden es
    mejor que otro; la energía no entra porque depende de la curva)."""
    sequence = ([previous] if previous is not None else []) + list(ordered)
    pairs = list(zip(sequence, sequence[1:]))
    if not pairs:
        return {"bpm": NEUTRAL, "key": NEUTRAL, "genre": NEUTRAL}
    return {"bpm": sum(bpm_fit(a.bpm, b.bpm) for a, b in pairs) / len(pairs),
            "key": sum(key_fit(a, b) for a, b in pairs) / len(pairs),
            "genre": sum(genre_fit(a.genre, b.genre) for a, b in pairs) / len(pairs)}
