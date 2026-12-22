"""El DJ estudia las canciones antes de elegir el cambio (`song_map` y `mix_study`): no cambia a mitad de un estribillo de la que
suena, no la quita justo cuando empieza uno, no hace entrar a la siguiente con el suyo ya empezado y no la tapa. Se prueba con cientos de
parejas inventadas (semilla fija), por la letra y por el sonido. Y la mesa: ondas del audio de verdad y dibujo en espejo.
Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_estudio_mezcla.py"""
import os
import random
import sys
import tempfile
import time
import wave

import _aislar  # noqa: F401  (datos temporales: no se tocan los del usuario)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from services import mix_planner, song_map  # noqa: E402
from services.mix_types import KIND_CUT, BeatGrid  # noqa: E402


def check(label, cond):
    print(("OK   " if cond else "FALLO"), label, flush=True)


# ---- 1. el mapa de la canción por su letra -----------------------------------------------------------------------------------
def letra(coros, estrofas):
    """Letra inventada con tiempos: cada estribillo repite las mismas cuatro líneas; las estrofas no repiten nada."""
    lines = [(t + 3 * k, f"coro linea numero {k} siempre igual") for t in coros for k in range(4)]
    words = random.Random(3)
    lines += [(t + 3 * k, " ".join("".join(words.choices("abcdefghijklmnoprstu", k=6)) for _ in range(5))) for t in estrofas for k in range(4)]
    return [(int(t * 1000), text) for t, text in sorted(lines)]


mapa = song_map.build(200.0, None, letra((40, 100, 160), (15, 70, 130)))
starts = [round(s) for s, _ in (mapa or {}).get("chorus", ())]
check(f"por la letra: los tres estribillos que se repiten ({starts})", starts == [40, 100, 160])
check("y se sabe que sale de la letra", bool(mapa) and mapa["source"] == "letra")
check("sin letra ni estructura no se inventa nada", not (song_map.build(200.0, None, []) or {}).get("chorus"))


# ---- 2. dónde cae el cambio, con muchas parejas -------------------------------------------------------------------------------
def ficha(rng, bpm):
    grid = BeatGrid(rng.uniform(0.0, 0.5), bpm, confidence=0.9)
    phrase = grid.bar_s * 8
    n = rng.randint(10, 14)                                         # la canción, en frases de 8 compases
    coros = sorted(rng.sample(range(2, n - 1), rng.randint(2, 3)))
    if rng.random() < 0.2:
        coros[0] = 0                                                # algunas abren con el estribillo
    chorus = [(grid.bar_time(8 * k), grid.bar_time(8 * k) + phrase) for k in coros]
    seconds = int(phrase * n)
    energy = [0.95 if any(s <= t < e for s, e in chorus) else 0.8 for t in range(seconds)]
    return {"duration_s": float(seconds), "duration_ms": seconds * 1000, "intro_s": phrase, "outro_s": phrase, "bpm": bpm, "beatgrid": grid,
            "structure": {"events": [], "vocal": [], "energy": energy, "bass": [0.8] * seconds, "sections": [], "chorus": []},
            "song_map": {"chorus": chorus, "voice": [], "source": "letra"}}


rng = random.Random(12)
bad, cuts, reasons = {"a mitad": 0, "al empezar": 0, "tarde": 0, "tapado": 0, "pronto": 0}, 0, 0
N, t0 = 400, time.time()
for _ in range(N):
    bpm = rng.uniform(95, 128)
    a, b = ficha(rng, bpm), ficha(rng, bpm * rng.uniform(0.97, 1.03))
    p = mix_planner.plan_transition(a, b, 16)
    bar, ratio = a["beatgrid"].bar_s, p.tempo_ratio_b or 1.0
    leave = p.a_start_s + (p.bass_swap_at if p.length_s else 0.0)
    bad["a mitad"] += any(s + bar * 1.5 < leave < e - bar * 1.5 for s, e in a["song_map"]["chorus"])
    bad["al empezar"] += any(abs(s - leave) < bar for s, _ in a["song_map"]["chorus"])
    bad["tarde"] += any(s + bar < p.b_start_s < e - bar for s, e in b["song_map"]["chorus"])
    entered = p.b_start_s + (leave - p.a_start_s) * ratio
    bad["tapado"] += any(min(entered, e) - max(p.b_start_s, s) > bar * 2.5 for s, e in b["song_map"]["chorus"])
    bad["pronto"] += leave < a["duration_s"] * 0.5
    cuts += p.kind == KIND_CUT
    reasons += "estribillo" in p.reason
ms = (time.time() - t0) / N * 1000
check(f"nunca se cambia a mitad de un estribillo de la que suena ({bad['a mitad']} de {N})", bad["a mitad"] == 0)
check(f"ni se quita cuando va a empezar otro ({bad['al empezar']} de {N})", bad["al empezar"] <= N * 0.02)
check(f"la que entra no lo hace con su estribillo ya empezado ({bad['tarde']} de {N})", bad["tarde"] == 0)
check(f"ni queda tapado debajo de la otra ({bad['tapado']} de {N})", bad["tapado"] <= N * 0.02)
check(f"no se quita una canción antes de la mitad ({bad['pronto']} de {N})", bad["pronto"] == 0)
check(f"con tempos parecidos se mezcla casi siempre ({cuts} cortes de {N})", cuts <= N * 0.25)
check(f"el motivo habla de los estribillos ({reasons} de {N})", reasons == N)
check(f"elegir el momento tarda poco ({ms:.0f} ms por pareja)", ms < 400)

# ---- 3. las ondas de la mesa salen del audio ----------------------------------------------------------------------------------
import numpy as np  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

app = QApplication.instance() or QApplication([])
from ui.dj_deckwave import RATE, DeckWave, MixCurve, WaveStore, measure  # noqa: E402

folder = tempfile.mkdtemp()
path = os.path.join(folder, "onda.wav")
t = np.arange(44100 * 6) / 44100
sound = np.where(t < 3, 0.02, 0.8) * np.sin(2 * np.pi * 80 * t)     # tres segundos casi callados y tres con un bajo fuerte
with wave.open(path, "wb") as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(44100)
    f.writeframes((sound * 32000).astype("<i2").tobytes())
low, middle, high = measure(path)
quiet, loud = low[RATE:2 * RATE], low[4 * RATE:5 * RATE]
check(f"la onda sigue al audio: {sum(quiet) / len(quiet):.0f} callada, {sum(loud) / len(loud):.0f} fuerte",
      sum(loud) / len(loud) > 200 > 60 > sum(quiet) / len(quiet))
check("y separa los graves: un bajo no pinta medios", low[4 * RATE] > 200)
store = WaveStore()
check("pedir una onda no espera", store.get(path) is None)
limit = time.time() + 20
while store.get(path) is None and time.time() < limit:
    time.sleep(0.02)
check("y al rato está", store.get(path) is not None)
check(f"los vúmetros miden el sonido ({store.level(path, 1.0):.2f} y {store.level(path, 4.5):.2f})", store.level(path, 4.5) > 0.3 > store.level(path, 1.0))
check("un archivo que no existe no rompe nada", store.get(os.path.join(folder, "nada.mp3")) is None and store.level("", 1.0) == 0.0)

left, right = DeckWave("#00D2FF", True), DeckWave("#FF3344", False)
for deck in (left, right):
    deck.resize(300, 80)
    deck.setState((low, middle, high), 3.0, BeatGrid(0.0, 120.0, confidence=0.9), ((3.5, 5.0),), (4.0, 5.0), True)
    deck.grab()
check("en espejo: lo que viene está a la izquierda en A y a la derecha en B", left._x(4.0) < left._x(3.0) and right._x(4.0) > right._x(3.0))
check("y las dos agujas miran al mezclador", left._x(3.0) > 150 > right._x(3.0))
curve = MixCurve("#00D2FF", "#FF3344")
curve.resize(160, 90)
for plan in (None, p, mix_planner.plan_transition(ficha(rng, 90.0), ficha(rng, 125.0), 16)):
    curve.setPlan(plan, 10.0)
    curve.grab()
check("el dibujo de la mezcla se pinta sin plan, con mezcla y con corte", True)
