"""Un solo pulso (modo DJ): el BPM de partida puede venir mal por 3:4, 3:2 o 5:8 (el estimador rápido se engancha a un patrón de
dembow o de tresillos) y entonces en la mezcla suenan dos ritmos cruzados. Se comprueba que la rejilla no se fía de una pista así,
que la ficha se queda con el BPM de la rejilla, y que si de una de las dos canciones no se conocen los compases se corta en vez de
mezclar a ciegas. Audio sintético, sin sonido.  python pruebas/prueba_pulso.py"""
import logging

import _banco_dj as bd
from _banco_dj import Rig, check

import numpy as np

from services import beatgrid, tempo, track_analysis
from services.mix_types import KIND_CUT

logging.getLogger("services.dj_engine").setLevel(logging.CRITICAL)
SR = beatgrid.SAMPLE_RATE


def dembow(bpm, dur=90.0, seed=3):
    """Reguetón de juguete: bombo en cada golpe, caja en el patrón 3-3-2 y bajo que cambia cada 8 compases."""
    rng = np.random.default_rng(seed)
    n, beat = int(dur * SR), 60.0 / bpm
    x = np.zeros(n, np.float32)

    def put(at, s):
        i = int(at * SR)
        if 0 <= i < n:
            m = min(len(s), n - i)
            x[i:i + m] += s[:m]

    t = np.arange(int(0.25 * SR)) / SR
    kick = (0.8 * np.sin(2 * np.pi * np.cumsum(50 + 90 * np.exp(-t * 30)) / SR) * np.exp(-t * 12)).astype(np.float32)
    k = 0
    while k * beat < dur:
        put(k * beat, kick)
        if k % 2 == 0:
            for off in (0.75, 1.5):
                m = int(0.09 * SR)
                put((k + off) * beat, (0.35 * rng.standard_normal(m) * np.exp(-np.arange(m) / SR * 45)).astype(np.float32))
        k += 1
    tt = np.arange(n) / SR
    notes = np.array([55.0, 65.4, 49.0, 73.4])[(tt // (32 * beat)).astype(int) % 4]
    return x + (0.12 * np.sin(2 * np.pi * np.cumsum(notes) / SR)).astype(np.float32)


# ---- la rejilla no se cree una pista equivocada por 3:4, 3:2 o 5:8 --------------------------------------------------------------
for real, name, hint in ((108.0, "3:4", 81.0), (86.0, "3:2", 129.0), (124.0, "5:8", 77.5), (95.0, "sin pista", None)):
    grid = beatgrid.compute(dembow(real), hint)
    ok = grid is not None and tempo.same_pulse(grid.bpm, real)
    check(f"canción de {real:g} BPM con la pista mala ({name}: {hint}): la rejilla da {grid.bpm if grid else None}", ok)

# ---- y la ficha se queda con el BPM de la rejilla, no con el de la pista ---------------------------------------------------------
res = {"bpm": 81.0}
track_analysis._add_beatgrid(dembow(108.0), res)
check(f"la ficha pasa de 81 a {res['bpm']} BPM", tempo.same_pulse(res["bpm"], 108.0))
res = {"bpm": 54.0}
track_analysis._add_beatgrid(dembow(108.0), res)
check(f"la mitad o el doble es el mismo pulso: el BPM que ya había no cambia ({res['bpm']})", res["bpm"] == 54.0)

# ---- sin compases en una de las dos, corte: nada de mezclar a ciegas ------------------------------------------------------------
SONGS = {"A": dict(dur=70, freq=220.0, bpm=120.0), "B": dict(dur=70, freq=330.0, bpm=120.0)}


def info(blind):
    def f(path):
        d = bd.info_of(SONGS, path)
        if path in blind:
            d["beatgrid"] = None
        return d
    return f


for blind, name in ((("B",), "la que entra"), (("A",), "la que suena"), ((), "ninguna")):
    r = Rig(SONGS, {"A": "B"}, info=info(blind))
    plan = r.start()["plan"]
    r.sess.stop()
    cut = plan.kind == KIND_CUT
    check(f"sin rejilla en {name}: {'corte' if cut else 'mezcla'}" + (f" ({plan.reason[-90:]})" if cut else ""), cut == bool(blind))

# ---- una canción que cambia de tempo a mitad: cada punta con el suyo --------------------------------------------------------------
same = dembow(100.0, 180.0)
check(f"si no cambia, no hay rejillas aparte ({beatgrid.sides(same, beatgrid.compute(same, None))})",
      beatgrid.sides(same, beatgrid.compute(same, None)) == {})
res = {"bpm": 98.0}
track_analysis._add_beatgrid(np.concatenate([dembow(98.0, 90.0), dembow(108.0, 90.0)]), res)
sides = track_analysis.sides_from(res)
start, end = (sides.get(k) or track_analysis.grid_from(res) for k in ("in", "out"))
check(f"de 98 a 108 BPM: empieza a {start and start.bpm} y acaba a {end and end.bpm}",
      start is not None and end is not None and abs(start.bpm - 98) < 0.3 and abs(end.bpm - 108) < 0.3)
late = (end.first_beat_s - 90.0) / end.beat_s if end else 0.5
check(f"y la rejilla del final cae en sus golpes (a {abs(late - round(late)):.2f} golpes)", abs(late - round(late)) < 0.08)
check("un dato guardado roto no rompe nada", track_analysis.sides_from({"beat_sides": "{mal"}) == {} and track_analysis.sides_from({}) == {})


def info_sides(path):
    d = bd.info_of(SONGS, path)
    if path == "A":
        d["grid_sides"] = {"out": bd.BeatGrid(0.0, 126.0, confidence=0.9)}
    return d


r = Rig(SONGS, {"A": "B"}, info=info_sides)
plan = r.start()["plan"]
r.sess.stop()
check(f"la que entra se cuadra con el tempo del FINAL de la que sale (B se acelera por {plan.tempo_ratio_b})",
      plan.kind != KIND_CUT and abs(plan.tempo_ratio_b - 126.0 / 120.0) < 0.002)
