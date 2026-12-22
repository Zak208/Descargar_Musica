"""Cómo entrega una canción a la siguiente, como lo haría un DJ: el ritmo de B cae en el cambio de graves, tras un corte B entra con
fuerza, los dos cuerpos no suenan juntos más de 4 compases, y el relevo por bandas (agudos, medios, graves) nunca deja dos bajos ni
ninguno. También: el volumen estimado de una canción sin medir, una A que ya se ha ido antes de la mezcla y cargar con varios hilos a
la vez. Audio sintético, sin sonido.
Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_relevo_dj.py"""
import subprocess
import sys

import _banco_dj as bd  # noqa: F401  (datos temporales y rutas)
from _banco_dj import SR, check

import numpy as np

from services import deck_gain, dj_dsp, mix_planner
from services.dj_engine import EngineSession
from services.mix_types import KIND_BLEND, KIND_CUT, BeatGrid, TransitionPlan

GRID = BeatGrid(0.0, 120.0, confidence=0.9)                     # compás de 2 s
DUR = 240


def ficha(intro=8.0, outro=48.0, bass_from=0, bass_to=DUR, bpm=120.0, bass=True):
    d = {"duration_s": float(DUR), "intro_s": intro, "outro_s": outro, "bpm": bpm, "beatgrid": BeatGrid(0.0, bpm, confidence=0.9)}
    if bass:
        low = [0.8 if bass_from <= t < bass_to else 0.1 for t in range(DUR)]
        d["structure"] = {"events": [], "vocal": [], "energy": [], "sections": [], "bass": low}
    return d


# ---- planificador -----------------------------------------------------------------------------------------------------------
p = mix_planner.plan_transition(ficha(), ficha(bass_from=24))
arrives = (24.0 - p.b_start_s) / p.tempo_ratio_b
check(f"el bajo de B (24 s, mucho después de su intro de 8 s) entra justo en el cambio de graves ({arrives:.2f} s, cambio a los "
      f"{p.bass_swap_s:.2f} s)", p.kind == KIND_BLEND and abs(arrives - p.bass_swap_s) < 0.05)
check("y ese cambio cae en un comienzo de compás de A", abs(GRID.bar_at(p.a_start_s + p.bass_swap_s) % 1.0) < 1e-6)
late = mix_planner.plan_transition(ficha(), ficha(bass_from=100))
check(f"si el bajo de B tarda demasiado (100 s) no se salta media canción para encontrarlo (entra en {late.b_start_s} s)", late.b_start_s <= 32.0)
early = mix_planner.plan_transition(ficha(bass_to=194), ficha(bass_from=0))
check(f"si A se queda sin bajo al empezar la mezcla, B toma los graves antes de la mitad ({early.bass_swap_s} de {early.length_s} s)",
      early.bass_swap_s < early.length_s / 2)
plain = mix_planner.plan_transition(ficha(bass=False), ficha(bass=False))
check(f"sin curvas de graves, el cambio va a la mitad ({plain.bass_swap_s} de {plain.length_s} s)", abs(plain.bass_swap_s - plain.length_s / 2) <= 1.0)

both = mix_planner.plan_transition(ficha(outro=4.0, bass=False), ficha(intro=2.0, bass=False))
check(f"dos canciones sin intro ni final: como mucho 4 compases (8 s) de los dos cuerpos a la vez ({both.length_s} s)",
      both.kind == KIND_BLEND and both.length_s <= 10.0)

cut = mix_planner.plan_transition(ficha(), ficha(bass_from=16, bpm=150.0))
check(f"corte por tempo (120 y 150): B entra donde arranca su ritmo, no por la intro ({cut.b_start_s} s)",
      cut.kind == KIND_CUT and abs(cut.b_start_s - 16.0) < 0.9)

# ---- relevo por bandas --------------------------------------------------------------------------------------------------------
N = 16 * SR
plan = TransitionPlan(0.0, 0.0, 16.0, bass_swap_s=10.0)
for quick in (False, True):
    name = "rápido" if quick else "normal"
    (la, ma, ha), (lb, mb, hb) = dj_dsp.eq_swap_gains(N, plan, quick)
    c = 10 * SR
    check(f"relevo {name}: los graves cambian de golpe en su compás, sin dos bajos ni ninguno",
          la[c - SR // 10] > 0.999 and lb[c - SR // 10] < 0.001 and la[c + SR // 10] < 0.001 and lb[c + SR // 10] > 0.999
          and float(np.abs(la + lb - 1.0).max()) < 1e-5)
    check(f"relevo {name}: medios y agudos con potencia constante (sin bajón de volumen)",
          max(float(np.abs(x * x + y * y - 1.0).max()) for x, y in ((ma, mb), (ha, hb))) < 1e-4)
    half = [int(np.argmax(g >= np.sqrt(0.5))) for g in (hb, mb, lb)]
    check(f"relevo {name}: primero los agudos ({half[0] / SR:.1f} s), después medios y graves ({half[1] / SR:.1f} y {half[2] / SR:.1f} s)",
          half[0] < half[1] <= half[2] + SR // 2)
    ga, gb = dj_dsp.eq_mid_gains(N, plan, quick)
    check(f"relevo {name}: el puntuador usa los mismos medios que suenan", np.array_equal(ga, ma) and np.array_equal(gb, mb))
t = np.arange(N) / SR
A = np.stack([0.4 * np.sin(2 * np.pi * 60 * t)] * 2, axis=1).astype(np.float32)
B = np.stack([0.4 * np.sin(2 * np.pi * 90 * t)] * 2, axis=1).astype(np.float32)
mix = dj_dsp.render_eq_swap(A, B, plan)
check("el audio empieza siendo A tal cual y acaba siendo B tal cual",
      mix.shape == (N, 2) and float(np.abs(mix[:200] - A[:200]).max()) < 1e-3 and float(np.abs(mix[-200:] - B[-200:]).max()) < 1e-3)


def tone(x, f):                                                 # amplitud de un tono en un segundo de audio
    k = np.arange(len(x)) / SR
    return 2 * abs(np.mean(x[:, 0] * np.exp(-2j * np.pi * f * k)))


before, after = mix[8 * SR:9 * SR], mix[11 * SR:12 * SR]
check(f"en el audio, solo el bajo de A antes del cambio y solo el de B después ({tone(before, 60):.2f}/{tone(before, 90):.3f} y "
      f"{tone(after, 60):.3f}/{tone(after, 90):.2f})", tone(before, 60) > 0.38 and tone(before, 90) < 0.01
      and tone(after, 90) > 0.38 and tone(after, 60) < 0.01)

# ---- relevo ajustado a lo que suena de verdad en cada banda ------------------------------------------------------------------------
BARS = [2.0 * k for k in range(9)]


def capas(low, mid, high):
    """Una canción de 16 s con un tono de 80 Hz, uno de 800 y uno de 6000, cada uno sonando solo entre (desde, hasta) segundos."""
    x = sum(0.2 * np.sin(2 * np.pi * f * t) * ((t >= lo) & (t < hi)) for f, (lo, hi) in ((80, low), (800, mid), (6000, high)))
    return np.stack([x] * 2, axis=1).astype(np.float32)


TODO = (0, 16)
fit = dj_dsp.eq_fit(capas(TODO, TODO, TODO), capas(TODO, TODO, TODO), plan, bars=BARS)
check(f"si las dos canciones están enteras, el relevo es el del plan ({fit})",
      fit["low"] == fit["mid"] == 10.0 and fit["high"][0] == 0.0)
fit = dj_dsp.eq_fit(capas(TODO, TODO, TODO), capas(TODO, TODO, (12, 16)), plan, bars=BARS)
check(f"B no tiene agudos hasta 12 s: los de A no se van antes ({fit['high']})", fit["high"][0] >= 8.0)
mix = dj_dsp.render_eq_swap(capas(TODO, TODO, TODO), capas(TODO, TODO, (12, 16)), plan, fit=fit)
fixed = dj_dsp.render_eq_swap(capas(TODO, TODO, TODO), capas(TODO, TODO, (12, 16)), plan)
check(f"y a los 9 s se siguen oyendo ({tone(mix[9 * SR:10 * SR], 6000):.2f}; con los momentos fijos, "
      f"{tone(fixed[9 * SR:10 * SR], 6000):.2f})", tone(mix[9 * SR:10 * SR], 6000) > 0.15 and tone(fixed[9 * SR:10 * SR], 6000) < 0.01)
fit = dj_dsp.eq_fit(capas((0, 4), TODO, TODO), capas(TODO, TODO, TODO), plan, bars=BARS)
check(f"A se queda sin bajo a los 4 s: B lo toma en ese compás ({fit['low']} s)", abs(fit["low"] - 4.0) < 0.01)
fit = dj_dsp.eq_fit(capas(TODO, TODO, TODO), capas((14, 16), TODO, TODO), plan, bars=BARS)
check(f"B no tiene bajo hasta 14 s: A lo mantiene hasta ese compás ({fit['low']} s)", abs(fit["low"] - 14.0) < 0.01)
fit = dj_dsp.eq_fit(capas(TODO, (0, 5), TODO), capas(TODO, TODO, TODO), plan, bars=BARS)
check(f"los medios se adelantan un compás como mucho ({fit['mid']} s)", abs(fit["mid"] - 8.0) < 0.01)
sub, voz = (np.stack([0.3 * np.sin(2 * np.pi * f * t[:3 * SR])] * 2, axis=1).astype(np.float32) for f in (45, 1500))
check(f"mismo RMS, distinto oído: 45 Hz suena más de 3 dB por debajo de 1500 Hz "
      f"({dj_dsp.ear_level(sub):.1f} y {dj_dsp.ear_level(voz):.1f} LUFS)", dj_dsp.ear_level(sub) < dj_dsp.ear_level(voz) - 3.0)
check("nivel percibido de un silencio: None", dj_dsp.ear_level(np.zeros((SR, 2), np.float32)) is None)

# ---- volumen estimado de una canción sin medir ---------------------------------------------------------------------------------
rng = np.random.default_rng(3)
noise = rng.standard_normal((30 * SR, 2)).astype(np.float32) * 0.1
est = deck_gain.estimate_lufs(noise)
check(f"volumen estimado: ruido de -20 dB por canal en estéreo, unos -17,7 LUFS ({est:.1f})", abs(est + 17.7) < 0.3)
half_silent = np.concatenate([noise, np.zeros_like(noise)])
check("un rato de silencio no cambia la estimación", abs(deck_gain.estimate_lufs(half_silent) - est) < 0.1)
check("silencio o demasiado corto: None", deck_gain.estimate_lufs(np.zeros((SR, 2), np.float32)) is None
      and deck_gain.estimate_lufs(noise[:100]) is None)


# ---- A ya se ha ido cuando empezaría la mezcla -----------------------------------------------------------------------------------
class Pista:
    def __init__(self, data):
        self.data, self.frames = data, len(data)


gone = np.concatenate([noise, 0.03 * noise[:7 * SR]])           # 30 s de música y 7 s 30 dB más abajo
q = EngineSession._before_silence(Pista(gone), TransitionPlan(31.0, 0.0, 6.0), None)
check(f"A calla en 30 s y la mezcla iba de 31 a 37: se adelanta y acaba donde A aún suena ({q.a_start_s} a {q.a_start_s + 6.0} s)",
      29.0 <= q.a_start_s + 6.0 <= 30.1 and "decae" in q.reason)
soft = np.concatenate([noise, 0.6 * noise[:7 * SR]])            # un final 4 dB más suave pero que se oye
q = EngineSession._before_silence(Pista(soft), TransitionPlan(31.0, 0.0, 6.0), None)
check(f"un final solo algo más suave se mezcla como estaba ({q.a_start_s} s)", q.a_start_s == 31.0)

# ---- varios hilos cargando a la vez en un proceso recién abierto ------------------------------------------------------------------
CODE = """
import sys, threading
sys.path.insert(0, {src!r})
from services import audio_engine, key_detect, pcm_loader
for m in (audio_engine, key_detect, pcm_loader):
    m._numpy_checked, m._numpy_module = False, None
go, bad = threading.Barrier(8), []
def run():
    go.wait()
    for m in (audio_engine, key_detect, pcm_loader):
        if m._numpy() is None:
            bad.append(m.__name__)
ts = [threading.Thread(target=run) for _ in range(8)]
[x.start() for x in ts]; [x.join() for x in ts]
print("mal" if bad else "bien", bad)
"""
src = next(x for x in sys.path if x.replace("\\", "/").endswith("/src"))
out = subprocess.run([sys.executable, "-c", CODE.format(src=src)], capture_output=True, text=True, timeout=60).stdout.strip()
check(f"ocho hilos a la vez: ninguno cree que falta numpy ({out})", out.startswith("bien"))

print("FIN", flush=True)
