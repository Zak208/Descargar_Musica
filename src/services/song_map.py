"""Mapa de una canción para el modo DJ: dónde están los estribillos y dónde se canta. Con esto `mix_planner` estudia las dos
canciones y elige un cambio que no pise lo mejor de ninguna.

Puro (sin Qt, sin red y sin numpy). Dos fuentes, por orden de fiabilidad:

1. **La letra con tiempos** guardada en el equipo (`lyrics_store`). El estribillo es lo que se repite: se buscan tramos de
   varias líneas que vuelven a sonar al menos `FAR_S` más tarde. Además dice en qué momento acaba cada frase cantada.
   No se usa si no parece de esta versión de la canción (una remezcla, un directo): ver `_fits`.
2. **El sonido** (`structure.analyse`, clave `chorus`): tramos cuyo espectro se repite casi igual. Sin letra no se sabe dónde
   acaba cada frase cantada (`voice` queda vacío).

El mapa es {"chorus": [(inicio, fin)], "voice": [(inicio, fin)], "source": "letra" | "sonido"}, en segundos."""
import difflib
import re
import unicodedata

MIN_LINES = 3           # un estribillo son al menos estas líneas seguidas...
MIN_S = 6.0             # ...y dura al menos esto
FAR_S = 20.0            # lo que se repite antes de esto es un eco dentro de la misma parte, no otro estribillo
JOIN_S = 6.0            # dos tramos repetidos separados por menos de esto son el mismo estribillo
SAME = 0.7              # parecido de dos líneas para darlas por la misma (cambian un «ey» o una palabra)
LINE_MIN_S = 3.0        # una línea no dura más que esto + lo que piden sus palabras, aunque la siguiente tarde en llegar
WORD_S = 0.55
MAX_SHARE = 0.65        # si «todo» se repite, no distingue nada: no hay estribillo que respetar
SOUND_EDGE_S = 2.0      # por el sonido, los bordes salen recortados más o menos esto (el parecido se promedia en tramos de 8 s)
SOUND_JOIN_S = 14.0     # y un estribillo largo puede salir en dos trozos
SOUND_TAIL_S = 16.0     # si a la canción le queda esto tras su último estribillo, es que acaba con él (repetido con adornos)
SOUND_LOUD = 0.1        # y «se apaga» cuando baja de esto (3 dB) por debajo de lo normal
MIN_COVER = 0.55        # la letra tiene que llegar al menos hasta aquí de la canción (si no, es de otra versión)
MIN_TIMED_LINES = 8


def _words(text: str) -> str:
    text = unicodedata.normalize("NFD", re.sub(r"\(.*?\)|\[.*?\]", "", text.lower()))
    return re.sub(r"[^a-z0-9 ]+", "", "".join(c for c in text if not unicodedata.combining(c))).strip()


def _same(a: str, b: str) -> bool:
    if a == b:
        return True
    m = difflib.SequenceMatcher(None, a, b)
    return m.real_quick_ratio() >= SAME and m.quick_ratio() >= SAME and m.ratio() >= SAME


def _fits(lines, duration) -> bool:
    return (len(lines) >= MIN_TIMED_LINES and lines[-1][0] <= duration + 1.0 and lines[-1][0] >= duration * MIN_COVER)


def _line_ends(lines, duration) -> list:
    ends = []
    for i, (t, words) in enumerate(lines):
        after = next((x for x, _ in lines[i + 1:i + 4] if x > t + 0.05), duration)
        ends.append(min(after, t + max(LINE_MIN_S, WORD_S * len(words.split()) + 1.5), duration))
    return ends


def _joined(spans, gap) -> list:
    out = []
    for s, e in sorted(spans):
        if out and s - out[-1][1] < gap:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def from_lyrics(synced_lines, duration: float):
    """El mapa a partir de la letra con tiempos ([(ms, texto)]), o None si no vale para esta canción. `chorus` puede quedar vacío
    (una canción sin nada que se repita)."""
    lines = [(ms / 1000.0, _words(text)) for ms, text in synced_lines or ()]
    lines = [(t, w) for t, w in lines if w]
    if not duration or not _fits(lines, duration):
        return None
    n, ends = len(lines), _line_ends(lines, duration)
    repeated = [False] * n
    for lag in range(1, n):
        i = 0
        while i + lag < n:
            if not _same(lines[i][1], lines[i + lag][1]):
                i += 1
                continue
            last = k = i
            while k + 1 + lag < n and k - last <= 1:        # se perdona una línea distinta en medio
                k += 1
                if _same(lines[k][1], lines[k + lag][1]):
                    last = k
            if last - i + 1 >= MIN_LINES and ends[last] - lines[i][0] >= MIN_S and lines[i + lag][0] - lines[i][0] >= FAR_S:
                for q in range(i, last + 1):
                    repeated[q] = repeated[q + lag] = True
            i = last + 1
    chorus = _joined([(lines[q][0], ends[q]) for q in range(n) if repeated[q]], JOIN_S)
    if sum(e - s for s, e in chorus) > MAX_SHARE * duration:
        chorus = []
    return {"chorus": [(round(s, 2), round(e, 2)) for s, e in chorus],
            "voice": [(round(t, 2), round(e, 2)) for (t, _), e in zip(lines, ends)], "source": "letra"}


def from_structure(structure):
    """El mapa a partir de la estructura calculada con el sonido, o None si no se encontró ningún estribillo."""
    chorus = _joined([(max(0.0, s - SOUND_EDGE_S), e + SOUND_EDGE_S) for s, e in (structure or {}).get("chorus") or ()], SOUND_JOIN_S)
    energy = (structure or {}).get("energy") or []
    if chorus and energy and len(energy) - chorus[-1][1] <= SOUND_TAIL_S:      # acaba en estribillo: llega hasta donde se apaga
        loud = sorted(energy)[len(energy) // 2] - SOUND_LOUD
        end = next((t for t in range(len(energy), 0, -1) if energy[t - 1] >= loud), 0)
        chorus[-1] = (chorus[-1][0], max(chorus[-1][1], float(end)))
    return {"chorus": chorus, "voice": [], "source": "sonido"} if chorus else None


def build(duration, structure=None, synced_lines=None):
    """El mejor mapa posible de una canción, o None si no se sabe nada de sus estribillos."""
    found = from_lyrics(synced_lines, duration) if synced_lines else None
    if found is None:
        return from_structure(structure)
    if not found["chorus"]:                                  # la letra no repite nada: puede que sí el sonido
        found["chorus"] = (from_structure(structure) or found)["chorus"]
    return found


def of(info):
    """El mapa de la ficha de una canción (`song_map`), o el de su `structure`, o None."""
    if not isinstance(info, dict):
        return None
    found = info.get("song_map")
    if isinstance(found, dict):
        return found
    structure = info.get("structure")
    return from_structure(structure) if isinstance(structure, dict) else None
