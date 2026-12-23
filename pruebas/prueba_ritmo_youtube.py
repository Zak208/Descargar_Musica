"""Ritmo y pausas con YouTube: huecos entre canciones, espera creciente tras un bloqueo y memoria al cerrar.
Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_ritmo_youtube.py"""
import os
import sys
import threading
import time

import _aislar  # noqa: F401  (datos temporales: no se tocan los del usuario)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from services import youtube_gate as gate
from services.network_service import is_youtube_block


def check(label, cond):
    print(("OK   " if cond else "FALLO"), label, flush=True)


check("hueco normal dentro de lo que recomienda yt-dlp (5 a 10 s)", 5 <= gate.GAP_S <= 10)
first_hour = gate.SLOW_AFTER + (3600 - gate.SLOW_AFTER * gate.GAP_S) / gate.SLOW_GAP_S
check(f"en una hora no se pasa de 300 canciones ({first_hour:.0f})", first_hour < 300)

gate.GAP_S = 0.4
t0, times = time.monotonic(), []
threads = [threading.Thread(target=lambda: (gate.wait_turn(), times.append(time.monotonic() - t0))) for _ in range(3)]
[t.start() for t in threads]
[t.join() for t in threads]
times.sort()
check("la primera sale al momento", times[0] < 0.2)
check("las que van a la vez se reparten en el tiempo", times[1] >= 0.38 and times[2] >= 0.78)

gate.GAP_S = 30
gate.wait_turn()
t0 = time.monotonic()
gate.wait_turn(lambda: time.monotonic() - t0 > 0.2)
check("cancelar corta la espera", time.monotonic() - t0 < 1)

errors = []


def waiting():
    try:
        gate.wait_turn()
    except gate.YouTubePaused as e:
        errors.append(e)


t = threading.Thread(target=waiting)
t.start()
time.sleep(0.2)
gate.note_block()
t.join(2)
check("si YouTube frena mientras otra espera, esa ya no llama", len(errors) == 1 and is_youtube_block(errors[0]))
check("primera pausa: media hora", 1790 < gate.remaining() <= 1800)
gate.note_block()
check("varias a la vez cuentan como un solo bloqueo", 1790 < gate.remaining() <= 1800)
gate.note_ok()
check("una que ya estaba bajando no borra la pausa", gate.blocked())

gate._state = None
check("la pausa sigue al cerrar y abrir", 1780 < gate.remaining() <= 1800 and gate.on_trial())
waits = []
for _ in range(6):
    gate.allow_trial()
    gate.note_block()
    waits.append(round(gate.remaining() / 3600))
check("cada bloqueo seguido alarga la espera, hasta un día", waits == [1, 2, 4, 12, 24, 24])
check("si toca mañana, lo dice", gate.resume_when().startswith("mañana a las "))
gate.allow_trial()
gate.note_ok()
check("al bajar una bien se olvida todo", not gate.blocked() and not gate.on_trial())

gate.STATE_FILE.write_text('{"until": 99999999999, "strikes": "x"}', encoding="utf-8")
gate._state = None
check("un archivo estropeado no bloquea las descargas", not gate.blocked())
gate.STATE_FILE.write_text('{"until": 99999999999, "strikes": 1}', encoding="utf-8")
gate._state = None
check("un reloj cambiado no deja esperando para siempre", gate.remaining() <= gate.WAITS_S[-1])
