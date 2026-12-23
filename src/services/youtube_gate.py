"""Ritmo y pausas con YouTube, para no provocar bloqueos ni alargarlos.

* Ritmo: entre una canción y la siguiente se deja un hueco (yt-dlp recomienda de 5 a 10 segundos y calcula un tope de
  unas 300 por hora sin cuenta). La primera sale al momento.
* Pausa: si YouTube frena la conexión, no se le vuelve a pedir ninguna canción hasta que pase un rato, y cada bloqueo
  seguido alarga la espera. Se guarda en disco: cerrar y abrir la aplicación no la reinicia.
"""
import logging
import threading
import time
from collections import deque

from config import APP_DATA_DIR, atomic_write_json, read_json

logger = logging.getLogger(__name__)

STATE_FILE = APP_DATA_DIR / "youtube_pausa.json"
WAITS_S = (30 * 60, 3600, 2 * 3600, 4 * 3600, 12 * 3600, 24 * 3600)      # espera tras el primer bloqueo, el segundo seguido...
GAP_S = 6.0                                           # hueco normal entre canciones
SLOW_GAP_S = 15.0                                     # hueco cuando ya van muchas en la última hora
SLOW_AFTER = 50

_lock = threading.RLock()
_starts: deque = deque()
_next_slot = 0.0
_state: dict | None = None


class YouTubePaused(RuntimeError):
    """No se ha llamado a YouTube porque la conexión sigue frenada."""

    def __init__(self):
        super().__init__("youtube en pausa: la conexión sigue frenada")


def _load() -> dict:
    global _state
    if _state is None:
        data = read_json(STATE_FILE, {}, dict)
        try:
            until, strikes = float(data.get("until", 0)), max(0, int(data.get("strikes", 0)))
        except (TypeError, ValueError):
            until, strikes = 0.0, 0
        # si el reloj del equipo cambió, nunca se espera más que la pausa más larga
        _state = {"until": min(until, time.time() + WAITS_S[-1]), "strikes": strikes}
    return _state


def _save() -> None:
    try:
        atomic_write_json(STATE_FILE, _state)
    except Exception as e:
        logger.warning(f"No se pudo guardar la pausa de YouTube: {e}")


def remaining() -> float:
    """Segundos que faltan para poder volver a probar (0 si no hay pausa)."""
    with _lock:
        return max(0.0, _load()["until"] - time.time())


def blocked() -> bool:
    return remaining() > 0


def on_trial() -> bool:
    """Tras un bloqueo se prueba con una sola canción; si baja, se vuelve al ritmo normal."""
    with _lock:
        return _load()["strikes"] > 0


def resume_when() -> str:
    """Cuándo se volverá a probar («a las 20:15» o «mañana a las 9:30»)."""
    then = time.localtime(time.time() + remaining() + 59)
    day = "" if then.tm_yday == time.localtime().tm_yday else "mañana "
    return f"{day}a las {then.tm_hour}:{then.tm_min:02d}"


def note_block() -> None:
    """YouTube ha frenado la conexión. Varias canciones a la vez cuentan como un solo bloqueo."""
    with _lock:
        state = _load()
        if state["until"] > time.time():
            return
        wait = WAITS_S[min(state["strikes"], len(WAITS_S) - 1)]
        state["strikes"] += 1
        state["until"] = time.time() + wait
        _save()
        logger.warning(f"YouTube ha frenado la conexión (bloqueo seguido n.º {state['strikes']}): pausa de {wait // 60} min")


def note_ok() -> None:
    """Una canción ha bajado bien: se olvida el bloqueo (salvo que haya empezado antes de la pausa actual)."""
    with _lock:
        state = _load()
        if state["strikes"] and state["until"] <= time.time():
            state.update(until=0.0, strikes=0)
            _save()


def allow_trial() -> None:
    """El usuario pide probar ya (por ejemplo, porque ha cambiado de red)."""
    with _lock:
        state = _load()
        if state["until"]:
            state["until"] = 0.0
            _save()


def _reserve() -> float:
    """Apunta una canción más y devuelve cuántos segundos debe esperar."""
    global _next_slot
    with _lock:
        now = time.monotonic()
        while _starts and now - _starts[0] > 3600:
            _starts.popleft()
        slot = max(now, _next_slot)
        _starts.append(slot)
        _next_slot = slot + (SLOW_GAP_S if len(_starts) > SLOW_AFTER else GAP_S)
        return slot - now


def check() -> None:
    if blocked():
        raise YouTubePaused()


def count_request() -> None:
    """Para los adelantos: cuentan para el ritmo pero no esperan (los pide el usuario para oírlos ya)."""
    check()
    _reserve()


def wait_turn(is_cancelled=lambda: False) -> None:
    """Espera el turno de esta canción. Si mientras tanto YouTube frena la conexión, no se llega a pedir."""
    check()
    end = time.monotonic() + _reserve()
    while (left := end - time.monotonic()) > 0:
        if is_cancelled():
            return
        check()
        time.sleep(min(0.2, left))
    check()
