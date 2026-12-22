"""Vuelta gradual al tempo original de B tras una mezcla con B estirada (dj_engine.EngineSession(tempo_ramp=True), lo normal): el
tempo pasa del de A al de B en 16 s de forma continua, en una sola carga, y al final se une al cuerpo original en el punto que da
la correlación. Con un cargador falso (estirado exacto, calculado aquí por integración numérica) se compara lo que sale con la
canción ideal: fase continua, sin clic, cuerpo de B en su sitio, posiciones y seek. Con FFmpeg y rubberband, dónde caen los golpes
de B tras la mezcla con y sin rampa, y que no aparezca ningún ataque de más.
Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_motor_rampa.py"""
import logging
import os
import shutil
import subprocess
import tempfile
import time
import wave

import _banco_dj as bd
from _banco_dj import SR, Rig, check, max_jump

import numpy as np

from services import dj_engine
from services.audio_engine import MixEngine
from services.deck_gain import deck_gain
from services.dj_engine import EngineSession
from services.mix_types import BeatGrid

logging.getLogger("services.dj_engine").setLevel(logging.CRITICAL)
bd.DEFAULTS["entry_gain"] = False     # se compara muestra a muestra; la ganancia de entrada: prueba_motor_ganancia.py


def song(dur, freq, bpm, **kw):
    return dict(dur=dur, freq=freq, bpm=bpm, **kw)


OUT_GRID = 1.0 / 1000           # paso (s de B) con que se integra la curva de tempo


def b_times(ratio, from_s, ramp_s, total_s):
    """(instantes de salida, instantes de B) desde el principio de un trozo: tempo `ratio` hasta `from_s` de B, luego una recta
    hasta 1,0 durante `ramp_s` de B y 1,0 después. Por integración numérica (no usa las fórmulas de dj_engine)."""
    b_ = np.arange(0.0, total_s + OUT_GRID, OUT_GRID)
    mid = b_[:-1] + OUT_GRID / 2
    tempo = ratio + (1.0 - ratio) * np.clip((mid - from_s) / ramp_s, 0.0, 1.0)
    return np.concatenate(([0.0], np.cumsum(OUT_GRID / tempo))), b_


class RampLoader(bd.FakeLoader):
    """El cargador falso del banco, que además sabe volver a tempo 1,0 poco a poco (`ramp`, como `pcm_loader.load`)."""
    late_s = 0.02                       # desplazamiento de la rampa, como el que deja rubberband: el motor debe encontrarlo

    def __call__(self, path, tempo_ratio=1.0, start_s=0.0, duration_s=None, ramp=None):
        if ramp is None:
            return super().__call__(path, tempo_ratio, start_s, duration_s)
        self.calls.append((path, tempo_ratio, start_s, duration_s, "rampa"))
        out_t, b_ = b_times(tempo_ratio, ramp[0] - self.late_s, ramp[1], duration_s)
        full = self.full(path)
        idx = (start_s + np.interp(np.arange(int(out_t[-1] * SR)) / SR, out_t, b_)) * SR
        return np.stack([np.interp(idx, np.arange(len(full)), full[:, ch]) for ch in range(2)], axis=1).astype(np.float32)


# ---- cargador falso: lo que sale es B leída con la curva de tempo, sin saltos de fase ---------------------------------------
plain_loader = bd.FakeLoader
bd.FakeLoader = RampLoader
SONGS = {"A": song(100, 220.0, 120.0), "B": song(100, 330.0, 124.0)}
r = Rig(SONGS, {"A": "B", "B": None})
st = r.start()
plan = st["plan"]
ratio = float(plan.tempo_ratio_b)
calls = [c for c in r.fake.calls if c[0] == "B" and c[1] != 1.0]
check(f"mezcla con B estirada ({ratio:.4f}): una sola carga trae la mezcla y la vuelta de tempo",
      len(calls) == 1 and calls[0][4] == "rampa" and abs(calls[0][1] - ratio) < 1e-9)
a_mix, n = round(plan.a_start_s * SR), round(plan.length_s * SR)
with r.sess._lock:
    pair = r.sess._pair
    b_body, chk, b_after, ramp_len = pair.b_body, dict(pair.check), pair.b_after, sum(len(x) for x, _ in pair.entry[1:])
check("la rampa se pudo unir con el original", chk.get("ramp") is True)
end_ramp = a_mix + n + ramp_len
r.pull_to(end_ramp + 3 * SR)
out = r.audio()
gb = deck_gain(bd.LUFS["B"], max(float(r.fake.full("B").max()), -float(r.fake.full("B").min())))
full_b = r.fake.full("B") * np.float32(gb)
mix_b = plan.length_s * ratio
out_t, b_t = b_times(ratio, mix_b + dj_engine.RAMP_LEAD_S - RampLoader.late_s, dj_engine.RAMP_S, mix_b + 40.0)
idx = np.arange(a_mix + n, end_ramp + 2 * SR)
tau = plan.b_start_s + np.interp((idx - a_mix) / SR, out_t, b_t)
err = np.abs(out[idx, 0] - np.interp(tau * SR, np.arange(len(full_b)), full_b[:, 0]))
check(f"lo que suena tras la mezcla es B con la curva de tempo, también al unirla con el original (error máximo {err.max():.4f})",
      err.max() < 0.03)
check(f"sin clic en ninguna unión (salto máximo {max_jump(out[a_mix - SR:]):.4f})", max_jump(out[a_mix - SR:]) < bd.CLICK)
check("después de la rampa, el cuerpo original de B tal cual", np.array_equal(out[end_ramp:end_ramp + SR], full_b[b_body:b_body + SR]))
worst = 0.0
for s_ in r.states:
    if s_["path"] == "B" and a_mix + n + 1000 <= s_["_frames"] < end_ramp + SR:
        worst = max(worst, abs(s_["position_s"] - (plan.b_start_s + float(np.interp((s_["_frames"] - a_mix) / SR, out_t, b_t)))))
check(f"la barra de posición sigue la curva de tempo durante la rampa (desvío máximo {worst * 1000:.0f} ms)", worst < 0.05)
r.sess.stop()

r = Rig(SONGS, {"A": "B"})
st = r.start()
r.sess.seek(st["plan"].a_start_s + 1.0)
st = r.tick()
check(f"seek dentro de la mezcla: a donde B queda al acabarla, sin saltarse también la rampa ({st['position_s']:.2f} s)",
      st["path"] == "B" and abs(st["position_s"] - b_after / SR) < 1e-6 and b_after < b_body)
r.sess.stop()


# ---- cuando no se puede: el empalme directo de siempre -----------------------------------------------------------------------
def fallback(label, songs, cls=RampLoader, **kw):
    bd.FakeLoader = cls
    rig = Rig(songs, {"A": "B", "B": None}, **kw)
    st_ = rig.start()
    with rig.sess._lock:
        pair_ = rig.sess._pair
        ok = not pair_.check.get("ramp") and len(pair_.entry) == 2 and pair_.b_after is None
        stop = pair_.a_mix + round(st_["plan"].length_s * SR)
    rig.pull_to(stop + 3 * SR)
    jump = max_jump(rig.audio()[stop - 3 * SR:])
    check(f"{label}: empalme directo de 20 ms, sin clic (salto {jump:.4f})", ok and jump < bd.CLICK)
    rig.sess.stop()


fallback("tempo_ramp=False", SONGS, tempo_ramp=False)
fallback("un cargador que no sabe hacer rampas", SONGS, cls=plain_loader)
fallback("B se acaba antes que la rampa", {"A": song(100, 220.0, 120.0), "B": song(26, 330.0, 124.0)})

real_align = dj_engine._ramp_align
dj_engine._ramp_align = lambda *a_: None
fallback("no se encuentra dónde unirla", SONGS)
dj_engine._ramp_align = real_align
bd.FakeLoader = plain_loader

# ---- con FFmpeg y rubberband: dónde caen los golpes de B tras la mezcla -----------------------------------------------------
from services import pcm_loader  # noqa: E402
from services.ffmpeg_service import FFmpegService  # noqa: E402

ffmpeg = FFmpegService.get_ffmpeg_path()


def onsets(x, thr):
    """Instantes (s) en que la envolvente pasa del umbral hacia arriba."""
    env = np.abs(x).max(axis=1)
    k = 44
    env = np.maximum.reduceat(env, np.arange(0, len(env), k))
    up = np.where((env[1:] >= thr) & (env[:-1] < thr))[0] + 1
    out = []
    for i in up:
        j = i * k
        seg = np.abs(x[j - k:j + k]).max(axis=1)
        out.append((j - k + int(np.argmax(seg >= thr))) / SR)
    out = np.array(out)
    return out[np.concatenate(([True], np.diff(out) > 0.015))] if len(out) else out     # el mismo golpe (12 ms) cuenta una vez


if not ffmpeg or not pcm_loader.rubberband_available():
    print("AVISO sin FFmpeg con rubberband: se salta la medida con el cargador real", flush=True)
else:
    tmp = tempfile.mkdtemp(prefix="motor_rampa_")
    try:
        paths = {}
        for name, freq, bpm in (("a", 220, 120.0), ("b", 330, 124.8)):
            pth = os.path.join(tmp, f"{name}.wav")
            beat = 60.0 / bpm
            t_ = np.arange(150 * SR) / SR                      # golpes exactos a la muestra (el «volume» de lavfi va por bloques)
            # golpes de percusión (ruido de 12 ms), no de tono puro: rubberband ondula el volumen de un tono puro incluso con el
            # tempo fijo y el detector vería ataques dobles que no tienen que ver con la rampa
            hit = np.random.default_rng(1).standard_normal(int(0.012 * SR)) * np.exp(-np.arange(int(0.012 * SR)) / (0.003 * SR))
            v = 0.08 * np.sin(2 * np.pi * freq * t_)
            for g_ in np.round(np.arange(0.0, 149.9, beat) * SR).astype(int):
                v[g_:g_ + len(hit)] += 0.6 * hit / np.abs(hit).max()
            pcm = (np.stack([v, v], axis=1) * 32767).astype("<i2")
            with wave.open(pth, "wb") as wf:
                wf.setnchannels(2)
                wf.setsampwidth(2)
                wf.setframerate(SR)
                wf.writeframes(pcm.tobytes())
            paths[pth] = {"duration_ms": 150000, "intro_ms": 8000, "outro_ms": 30000, "bpm": bpm,
                          "beatgrid": BeatGrid(0.0, bpm, confidence=0.9), "tone": "8A"}
        pa, pb = list(paths)
        results = {}
        for ramp in (False, True):
            eng = MixEngine()
            sess = EngineSession(eng, lambda p_: paths.get(p_, {}), lambda p_: pb if p_ == pa else None, tempo_ramp=ramp,
                                 lufs_stored=lambda p_: None, lufs_measure=lambda p_: None)
            sess.play(pa)
            t0 = time.monotonic()
            while time.monotonic() - t0 < 60:
                st = sess.tick()
                if st["plan"] is not None or st["error"]:
                    break
                time.sleep(0.02)
            plan = st["plan"]
            sess.seek(plan.a_start_s - 1.0)                        # desde 1 s antes de la mezcla (un seek dentro saltaría a B)
            sess.tick()
            eng.play(fade=False)
            out = eng.pull(int((1.0 + plan.length_s + 26.0) * SR))
            sess.stop()
            mix_end = 1.0 + plan.length_s
            found = onsets(out, 0.35 * float(np.abs(out[int((mix_end + 0.5) * SR):]).max()))
            found = found[found > mix_end + 0.1]
            results[ramp] = np.diff(found) * 1000.0
        beat_a, beat_b = 60000.0 / 120.0, 60000.0 / 124.8
        direct, smooth = results[False], results[True]
        print(f"INFO cargador real: entre golpe y golpe de B tras la mezcla, sin rampa {direct[:3].round(1)} ms; con rampa de "
              f"{smooth[0]:.1f} a {smooth[-1]:.1f} ms (A va a {beat_a:.1f} y B a {beat_b:.1f})", flush=True)
        check(f"con rubberband, el paso de un golpe al siguiente nunca cambia más de 2 ms (máximo {np.abs(np.diff(smooth)).max():.1f}) y no "
              f"hay ataques de más ({len(smooth) + 1} golpes)", np.abs(np.diff(smooth)).max() < 2.0 and len(smooth) > 40)
        check("empieza al tempo de A y acaba al de B", abs(smooth[0] - beat_a) < 2.0 and abs(smooth[-1] - beat_b) < 0.5)
    except subprocess.SubprocessError as e:
        print(f"AVISO no se pudieron generar los audios de prueba ({e}): se salta la medida real", flush=True)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

print("FIN", flush=True)
