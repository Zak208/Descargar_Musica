"""Lo que se pisa cuando dos canciones suenan a la vez (services/overlap.py) y lo que decide con eso el Auto DJ: notas que chocan,
dos voces a la vez y cuándo se cruzan los agudos. Audio sintético, sin sonido.
Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_solape.py"""
from _banco_dj import SR, check  # noqa: F401  (datos temporales y rutas)

import numpy as np

from services import dj_dsp, overlap
from services import transition_types as T
from services.mix_types import KIND_BLEND, BeatGrid, TransitionPlan

t = np.arange(12 * SR) / SR


def chord(*hz):
    x = sum(np.sin(2 * np.pi * f * k * t) / k for f in hz for k in (1, 2, 3))
    return np.repeat((0.06 * x)[:, None], 2, axis=1).astype(np.float32)


def voice(hz, vibrato=0.03):
    """Algo que se mueve como una voz: armónicos con mucho vibrato, en el centro del estéreo."""
    phase = 2 * np.pi * np.cumsum(hz * (1 + vibrato * np.sin(2 * np.pi * 5 * t))) / SR
    return np.repeat((0.08 * sum(np.sin(k * phase) / k for k in range(1, 9)))[:, None], 2, axis=1).astype(np.float32)


C, SHARP, G = chord(261.6, 329.6, 392.0), chord(277.2, 349.2, 415.3), chord(392.0, 493.9, 587.3)
same, near, bad = (overlap.clash(overlap.notes(C), overlap.notes(x)) for x in (C, G, SHARP))
check(f"un acorde choca más con el de un semitono al lado ({bad:.2f}) que con el de una quinta ({near:.2f}) o consigo mismo ({same:.2f})",
      bad > T.CLASH_BAD and bad > near + 0.3 and bad > same + 0.3)
sung, pad = np.median(overlap.voice_levels(voice(300.0))), np.median(overlap.voice_levels(C))
check(f"una voz se distingue de un acorde quieto ({sung:.0f} dB y {pad:.0f} dB)", sung > overlap.VOICE_ON_DB > pad)
both = overlap.measure(voice(300.0), voice(400.0), 6.0, 2.5)
one = overlap.measure(voice(300.0), C, 6.0, 2.5)
check(f"dos voces a la vez en todo el cruce ({both['voices']} s de 5), y ninguna si solo canta una ({one['voices']} s)",
      both["voices"] > 4 and one["voices"] < 0.5 and one["a_before"] > 4 and one["b_before"] < 0.5)
check("silencio, trozos cortos y nada: ni error ni choque", overlap.measure(C * 0, C * 0, 6.0, 2.5)["clash"] == 0.0
      and overlap.measure(C[:100], C[:100], 0.0, 1.0) is None)

plan = TransitionPlan(a_start_s=100.0, b_start_s=0.0, length_s=12.0, tempo_ratio_b=1.0, bass_swap_s=6.0, kind=KIND_BLEND, reason="")
info = {"duration_s": 200.0, "bpm": 120.0, "beatgrid": BeatGrid(0.0, 120.0, confidence=0.9), "outro_s": 20.0, "intro_s": 5.0}
A, B, FAR = dict(info, tone="8A"), dict(info, tone="8A"), dict(info, tone="2B")
quiet = {"voices": 0.0, "clash": 0.0, "a_before": 0.0, "b_before": 0.0}
kinds = [T.choose_type(A, b, plan, 120.0, overlap=o)[0] for b, o in ((B, quiet), (FAR, quiet), (B, dict(quiet, clash=0.9)),
                                                                     (B, dict(quiet, voices=2.0)), (FAR, None))]
check(f"voces o notas que chocan en el cruce, o la etiqueta de tono: basta con una para el relevo rápido ({kinds})",
      kinds == [T.TYPE_EQ_SWAP, T.TYPE_EQ_QUICK, T.TYPE_EQ_QUICK, T.TYPE_EQ_QUICK, T.TYPE_EQ_QUICK])

n = 12 * SR
for name, o, want in (("no canta A", dict(quiet, b_before=5.0), 1.0), ("solo canta A", dict(quiet, a_before=5.0), 0.5),
                      ("cantan las dos", dict(quiet, a_before=5.0, b_before=5.0), 0.0), ("sin medir", None, 1.0)):
    share = T.early_highs(o)
    high_a, high_b = (g[2] for g in dj_dsp.eq_swap_gains(n, plan, early_highs=share))
    at = int(4.79 * SR)                                         # justo antes de que empiece el cruce que espera al cambio
    check(f"agudos si {name}: B lleva {high_b[at]:.2f} antes del cambio, potencia constante y acaba B sola",
          share == want and abs(high_b[at] - np.sin(want * np.pi / 2)) < 0.02 and np.allclose(high_a ** 2 + high_b ** 2, 1.0, atol=1e-5)
          and high_a[0] > 0.99 and high_a[-1] < 0.01)
print("FIN")
