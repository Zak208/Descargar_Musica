"""Convierte errores técnicos en mensajes cortos y comprensibles."""


def friendly_error(raw) -> str:
    """Devuelve una explicación sencilla del problema, sin jerga técnica."""
    text = str(raw or "").lower()

    from services import youtube_gate
    from services.network_service import is_youtube_block
    if is_youtube_block(text):      # no es la canción: YouTube está frenando esta conexión
        when = f" No hace falta insistir: se podrá probar {youtube_gate.resume_when()}." if youtube_gate.blocked() else ""
        return "YouTube no deja descargar por ahora." + (when or " Espera un rato antes de reintentar.")
    if "archivo libre ocupado" in text:
        return "El archivo de música libre no responde ahora. Prueba dentro de un rato."
    if "cookies database" in text or "dpapi" in text or "failed to load cookies" in text or "cookies.txt" in text or ("cookie" in text and "copy" in text):
        return "No se puede leer la sesión de tu navegador. Revisa tu cuenta en Ajustes → YouTube."
    if any(k in text for k in ("getaddrinfo", "urlopen", "connection", "timed out", "timeout",
                               "network", "name or service", "temporary failure", "unreachable",
                               "max retries", "ssl")):
        try:
            from services import network_service
            network_service.note_failure()      # comprueba si de verdad se perdió la conexión
        except Exception:
            pass
        return "No hay conexión a internet. Revisa tu conexión e inténtalo de nuevo."
    if "requested format is not available" in text:
        return "YouTube no ofrece ahora el audio de esta canción. Prueba más tarde o con otra versión."
    if any(k in text for k in ("private video", "unavailable", "removed", "not available",
                               "copyright", "blocked", "no longer available", "terminated")):
        return "Esta canción no está disponible. Prueba con otra versión."
    if any(k in text for k in ("age-restricted", "age restricted", "confirm your age")):
        return "Esta canción tiene restricción de edad y no se puede descargar sin iniciar sesión."
    if any(k in text for k in ("sign in", "log in", "login required")):
        return "Esta canción requiere iniciar sesión y no se puede descargar."
    if "ffmpeg" in text or "ffprobe" in text:
        return "Falta un componente de audio. Cierra y vuelve a abrir la aplicación."
    if any(k in text for k in ("permission", "access is denied", "denegado", "read-only")):
        return "No se puede guardar en esa carpeta. Elige otra en Ajustes."
    if any(k in text for k in ("no space", "disk full", "espacio")):
        return "No hay espacio suficiente en el disco."
    if "http error 403" in text:
        return "El servidor ha rechazado la descarga. Espera un rato e inténtalo de nuevo."
    return "Algo no ha ido bien. Inténtalo de nuevo en unos segundos."
