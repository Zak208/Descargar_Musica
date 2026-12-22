"""Cortes del modo DJ (`dj_cuts` y los tipos con efecto): el efecto no sube a A antes del corte, la cola queda por debajo de B, el golpe
se encuentra a la muestra y se sabe si A se acaba sola y si B entra con base."""
import _aislar  # noqa: F401
import numpy as np

from services import dj_cuts, dj_fx
from services import transition_types as tt
from services.mix_types import KIND_CUT, SAMPLE_RATE as SR, TransitionPlan

bad = 0


def check(name, ok):
    global bad
    bad += not ok
    print(("OK    " if ok else "FALLO ") + name, flush=True)


def beats(bpm, seconds, seed, bass=True):
    """Bombo (o solo palmada) en cada golpe y un acorde flojo."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    x = 0.05 * (np.sin(2 * np.pi * 440 * t) + np.sin(2 * np.pi * 554 * t))
    rng = np.random.default_rng(seed)
    m = int(0.12 * SR)
    env = np.exp(-np.arange(m) / (0.03 * SR))
    hit = env * (0.7 * np.sin(2 * np.pi * 60 * np.arange(m) / SR) * bass + 0.15 * rng.standard_normal(m))
    for k in np.arange(0, seconds - 0.2, 60.0 / bpm):
        i = int(round(k * SR))
        x[i:i + m] += hit
    return np.repeat(x[:, None], 2, axis=1).astype(np.float32)


A, B = beats(100, 12.0, 1), beats(140, 12.0, 2)
beat = int(0.6 * SR)
c = 10 * beat
plan = TransitionPlan(c / SR, 0.0, 0.0, 1.0, None, KIND_CUT, "")
clean = tt.render_typed_parts(A[c - 4 * beat:c], B[:3 * beat], plan, tt.TYPE_CUT_BAR, 100)[0]
for kind in (tt.TYPE_ECHO_OUT, tt.TYPE_DELAY_DROP, tt.TYPE_REVERB_WASH, tt.TYPE_VINYL_BRAKE):
    x, tail = tt.render_typed_parts(A[c - 4 * beat:c], B[:3 * beat], plan, kind, 100, bpm_b=140)
    k = 4 * beat
    up = dj_cuts.loud_db(x[k - beat:k]) - dj_cuts.loud_db(clean[k - beat:k])
    wet = dj_cuts.loud_db(x[k:k + beat] - clean[k:k + beat])
    check(f"{kind}: con un plan de corte sale entero ({len(x)} + {len(tail)}) y A no sube antes del corte ({up:+.1f} dB)",
          len(x) == len(clean) and np.isfinite(x).all() and up <= 1.0)
    check(f"{kind}: la cola queda por debajo de B en su primer golpe ({wet if wet is None else round(wet - dj_cuts.loud_db(B[:beat]), 1)} dB)",
          wet is None or wet <= dj_cuts.loud_db(B[:beat]) - 5.0)
at = dj_cuts.near_hit(B, int(round(4 * 60 / 140 * SR)) + int(0.03 * SR))
real = int(round(4 * 60 / 140 * SR))
check(f"near_hit: con la rejilla 30 ms tarde encuentra el golpe ({(at - real) / SR * 1000:+.1f} ms)", -0.008 * SR <= at - real <= 0)
check("near_hit: sin golpes cerca, None", dj_cuts.near_hit(np.full((4 * SR, 2), 0.1, np.float32), 2 * SR) is None)
ending = A.copy()
ending[c:] *= 0.05
check("ends_alone: sí cuando A cae sola, no cuando sigue", dj_cuts.ends_alone(ending, c, 0.6) and not dj_cuts.ends_alone(A, c, 0.6))
end = dj_cuts.next_end(ending, c - 2 * beat, 2.4)
check(f"next_end: encuentra dónde se calla ({(end - c) / SR:+.2f} s)", abs(end - c) < 0.5 * SR)
check("next_end: None si sigue sonando", dj_cuts.next_end(A, c - 2 * beat, 2.4) is None)
check("has_base: bombo sí, palmas y acorde no", dj_cuts.has_base(B, 0, 0.43) and not dj_cuts.has_base(beats(140, 4.0, 3, bass=False), 0, 0.43))
info = {"bpm": 100, "energy": 0.8}
kinds = [tt.choose_type(info, {"bpm": 140}, plan, heard=h)[0] for h in ((True, True), (False, True), (False, False))]
check(f"choose_type en un corte según lo que se oye: {kinds}", kinds == [tt.TYPE_CUT_BAR, tt.TYPE_DELAY_DROP, tt.TYPE_ECHO_OUT])
wash = dj_fx.washout_reverb(A[:4 * SR], tail_s=1.0)
check("washout_reverb: la seca pierde los graves al final (antes se sumaba entera)",
      np.abs(np.fft.rfft(wash[3 * SR:4 * SR, 0]))[50:70].max() < 0.3 * np.abs(np.fft.rfft(A[3 * SR:4 * SR, 0]))[50:70].max())
print("FIN" if not bad else f"{bad} FALLOS")
raise SystemExit(bool(bad))
