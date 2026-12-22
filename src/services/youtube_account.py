"""Usar tu cuenta de YouTube para descargar, a través de la sesión que ya tengas abierta en un navegador.

La aplicación no pide ni conoce tu contraseña, y no guarda la sesión: solo apunta QUÉ navegador usar. yt-dlp lee la sesión de
ese navegador en tu equipo cada vez que descarga y se la enseña únicamente a YouTube. Nada de esto ocurre hasta que lo conectas.
"""
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QThread, Signal

logger = logging.getLogger(__name__)

LOGIN_URL = "https://www.youtube.com/account"          # sin sesión, YouTube lleva a su propia página para iniciarla
FIREFOX_URL = "https://www.mozilla.org/es-ES/firefox/new/"

# clave -> (nombre, programa, carpeta de datos). Firefox va primero: es el que deja leer la sesión sin problemas en Windows
BROWSERS = {
    "firefox": ("Firefox", "firefox.exe", r"%APPDATA%\Mozilla\Firefox\Profiles"),
    "opera_gx": ("Opera GX", "opera.exe", r"%APPDATA%\Opera Software\Opera GX Stable"),
    "opera": ("Opera", "opera.exe", r"%APPDATA%\Opera Software\Opera Stable"),
    "brave": ("Brave", "brave.exe", r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\User Data"),
    "vivaldi": ("Vivaldi", "vivaldi.exe", r"%LOCALAPPDATA%\Vivaldi\User Data"),
    "chrome": ("Google Chrome", "chrome.exe", r"%LOCALAPPDATA%\Google\Chrome\User Data"),
    "edge": ("Microsoft Edge", "msedge.exe", r"%LOCALAPPDATA%\Microsoft\Edge\User Data"),
}

OK, NO_SESSION, LOCKED, MISSING, FAILED = "ok", "sin_sesion", "ocupado", "falta", "error"


def name_of(key: str) -> str:
    return BROWSERS[key][0] if key in BROWSERS else ""


def _data_dir(key: str) -> Path:
    return Path(os.path.expandvars(BROWSERS[key][2]))


def installed(key: str) -> bool:
    return _data_dir(key).is_dir()


def ytdlp_spec(key: str) -> tuple | None:
    """Valor de `cookiesfrombrowser` para yt-dlp, o None si no se usa ninguna cuenta."""
    if key == "opera_gx":                       # yt-dlp solo conoce Opera a secas: se le da la carpeta
        return ("opera", str(_data_dir(key)))
    return (key,) if key in BROWSERS else None


def _program(key: str) -> str | None:
    if key in ("opera", "opera_gx"):            # los dos se llaman opera.exe
        folder = "Opera GX" if key == "opera_gx" else "Opera"
        exe = Path(os.path.expandvars(rf"%LOCALAPPDATA%\Programs\{folder}\opera.exe"))
        return str(exe) if exe.is_file() else None
    exe = BROWSERS[key][1]
    if sys.platform == "win32":
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                path = winreg.QueryValue(root, rf"Software\Microsoft\Windows\CurrentVersion\App Paths\{exe}")
                if path and os.path.isfile(path.strip('"')):
                    return path.strip('"')
            except OSError:
                continue
    return shutil.which(exe)


def open_login(key: str) -> bool:
    """Abre YouTube en ESE navegador (la sesión tiene que quedar en él). False si no se encontró el programa."""
    exe = _program(key)
    if not exe:
        return False
    try:
        subprocess.Popen([exe, LOGIN_URL], close_fds=True)
        return True
    except OSError as e:
        logger.warning(f"No se pudo abrir {name_of(key)}: {e}")
        return False


def check_session(key: str) -> str:
    """¿Hay una sesión de YouTube iniciada en ese navegador que se pueda leer? Solo mira si existe; no la guarda ni la apunta."""
    spec = ytdlp_spec(key)
    if spec is None or not installed(key):
        return MISSING
    try:
        from services import ytdlp_loader
        ytdlp_loader.get()
        from yt_dlp.cookies import extract_cookies_from_browser
        jar = extract_cookies_from_browser(*spec)
        names = {c.name for c in jar if c.domain.lstrip(".").endswith("youtube.com") and c.value}
    except FileNotFoundError:
        return NO_SESSION
    except PermissionError:
        return LOCKED
    except Exception as e:
        logger.warning(f"No se pudo leer la sesión de {name_of(key)}: {type(e).__name__}")
        return FAILED
    signed = "LOGIN_INFO" in names and names & {"SAPISID", "__Secure-1PAPISID", "__Secure-3PAPISID"}
    return OK if signed else NO_SESSION


def explain(key: str, state: str) -> str:
    name = name_of(key)
    if state == OK:
        return f"Listo: las descargas usarán tu cuenta de YouTube de {name}."
    if state == MISSING:
        return f"{name} no está instalado en este equipo."
    if state == LOCKED:
        return f"{name} tiene la sesión ocupada. Ciérralo del todo y vuelve a pulsar «Conectar»."
    if key == "firefox":
        return "No encuentro una sesión de YouTube en Firefox. Inicia sesión allí y vuelve a pulsar «Conectar»."
    return (f"No puedo leer una sesión de YouTube en {name}. Si ya la has iniciado, es que {name} la protege de otros programas: "
            "prueba con Firefox.")


class SessionCheckWorker(QThread):
    done = Signal(str, str)                 # navegador, estado

    def __init__(self, key: str, parent=None):
        super().__init__(parent)
        self.key = key

    def run(self):
        self.done.emit(self.key, check_session(self.key))
