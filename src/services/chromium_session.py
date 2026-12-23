"""Sesión de YouTube mediante Chromium gestionado por la aplicación (Playwright).

Abre un Chromium propio con perfil aislado dentro de `app_data/chromium_youtube/` para que el usuario inicie sesión
directamente en YouTube sin depender de Firefox ni cerrar Chrome/Edge. Las cookies de sesión de YouTube/Google se
exportan en formato Netscape (`cookies.txt`) para que `yt-dlp` descargue como usuario autenticado.
"""
from contextlib import contextmanager
import importlib.util
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

from PySide6.QtCore import QThread, Signal

import config

logger = logging.getLogger(__name__)

LOGIN_URL = "https://www.youtube.com/account"
OK, NO_SESSION, LOCKED, MISSING, FAILED = "ok", "sin_sesion", "ocupado", "falta", "error"

YOUTUBE_COOKIE_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "google.com",
    "googlevideo.com",
    "googleusercontent.com",
    "googleapis.com",
    "gstatic.com",
    "ytimg.com",
)
AUTH_SECONDARY_COOKIES = frozenset({"SAPISID", "__Secure-1PAPISID", "__Secure-3PAPISID"})

_profile_lock = threading.Lock()


@contextmanager
def acquire_profile_lock(is_cancelled=lambda: False, timeout_s: float = 180.0):
    """Serializa el acceso al perfil persistente de Chromium (solo una instancia puede abrirlo a la vez)."""
    deadline = time.monotonic() + timeout_s
    acquired = False
    while time.monotonic() < deadline:
        if is_cancelled():
            raise RuntimeError("Descarga cancelada por el usuario")
        if _profile_lock.acquire(timeout=0.25):
            acquired = True
            break
    if not acquired:
        raise PermissionError("El perfil de Chromium está ocupado.")
    try:
        yield
    finally:
        _profile_lock.release()


def session_dir() -> Path:
    return config.APP_DATA_DIR / "chromium_youtube"


def profile_dir() -> Path:
    return session_dir() / "perfil"


def cookies_file() -> Path:
    return session_dir() / "cookies.txt"


def playwright_available() -> bool:
    return importlib.util.find_spec("playwright") is not None


def _browsers_root() -> Path:
    custom = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if custom and custom != "0":
        return Path(custom)
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(local) / "ms-playwright"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "ms-playwright"
    return Path.home() / ".cache" / "ms-playwright"


def ensure_browsers_env() -> dict:
    """Asegura PLAYWRIGHT_BROWSERS_PATH en una ruta de usuario escribible (evita .local-browsers dentro de _internal en el .exe)."""
    root = _browsers_root()
    root.mkdir(parents=True, exist_ok=True)
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(root)
    env = os.environ.copy()
    env["PLAYWRIGHT_BROWSERS_PATH"] = str(root)
    return env


def find_chromium_executable() -> Path | None:
    """Busca el binario de Chromium instalado por Playwright sin arrancar Node.js (instantáneo para la UI)."""
    root = _browsers_root()
    if not root.is_dir():
        return None
    rel_candidates = (
        ("chrome-win64", "chrome.exe"),
        ("chrome-win", "chrome.exe"),
        ("chrome-linux", "chrome"),
        ("chrome-mac", "Chromium.app", "Contents", "MacOS", "Chromium"),
    )
    dirs = sorted(
        (d for d in root.iterdir() if d.is_dir() and d.name.startswith("chromium-")),
        key=lambda d: d.name,
        reverse=True,
    )
    for d in dirs:
        for rel in rel_candidates:
            exe = d.joinpath(*rel)
            if exe.is_file():
                return exe
    return None


def is_browser_installed() -> bool:
    return playwright_available() and find_chromium_executable() is not None


def _is_allowed_domain(domain: str) -> bool:
    clean = (domain or "").strip().lstrip(".").lower()
    return any(clean == base or clean.endswith("." + base) for base in YOUTUBE_COOKIE_DOMAINS)


def _is_youtube_domain(domain: str) -> bool:
    clean = (domain or "").strip().lstrip(".").lower()
    return clean == "youtube.com" or clean.endswith(".youtube.com")


def _clean_field(value) -> str:
    return str(value or "").replace("\r", "").replace("\n", "").replace("\t", "")


def has_youtube_auth_cookies(cookies: list[dict], now: float | None = None) -> bool:
    """Comprueba si la lista de cookies incluye una sesión iniciada y vigente de YouTube."""
    ts = time.time() if now is None else now
    names = set()
    for c in cookies or ():
        domain = str(c.get("domain") or "")
        name = str(c.get("name") or "")
        value = str(c.get("value") or "")
        if not name or not value or not _is_youtube_domain(domain):
            continue
        raw_exp = c.get("expires", 0)
        try:
            exp = float(raw_exp) if raw_exp is not None else 0.0
        except (TypeError, ValueError):
            exp = 0.0
        if exp > 0 and exp < ts:
            continue
        names.add(name)
    return "LOGIN_INFO" in names and bool(names & AUTH_SECONDARY_COOKIES)


def format_netscape_cookies(cookies: list[dict], now: float | None = None) -> str:
    """Serializa las cookies de YouTube/Google en formato Netscape compatible con yt-dlp."""
    ts = time.time() if now is None else now
    lines = [
        "# Netscape HTTP Cookie File",
        "# https://curl.se/docs/http-cookies.html",
        "# Generado por Descargador de Música (Chromium integrado)",
        "",
    ]
    for c in cookies or ():
        domain = _clean_field(c.get("domain"))
        name = _clean_field(c.get("name"))
        value = _clean_field(c.get("value"))
        if not domain or not name or not _is_allowed_domain(domain):
            continue
        raw_exp = c.get("expires", 0)
        try:
            exp_f = float(raw_exp) if raw_exp is not None else 0.0
        except (TypeError, ValueError):
            exp_f = 0.0
        if exp_f > 0 and exp_f < ts:
            continue
        expires = str(int(exp_f)) if exp_f > 0 else "0"
        include_subdomains = "TRUE" if domain.startswith(".") else "FALSE"
        path = _clean_field(c.get("path") or "/") or "/"
        secure = "TRUE" if c.get("secure") else "FALSE"
        lines.append("\t".join((domain, include_subdomains, path, secure, expires, name, value)))
    return "\n".join(lines) + "\n"


def save_cookies(cookies: list[dict], target: Path | None = None) -> Path:
    """Guarda las cookies en formato Netscape de forma atómica."""
    dest = Path(target) if target is not None else cookies_file()
    dest.parent.mkdir(parents=True, exist_ok=True)
    text = format_netscape_cookies(cookies)
    fd, tmp = tempfile.mkstemp(dir=str(dest.parent), prefix=dest.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, dest)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    return dest


def parse_netscape_cookies(path: Path | None = None) -> list[dict]:
    """Lee un archivo cookies.txt en formato Netscape (incluyendo líneas #HttpOnly_)."""
    src = Path(path) if path is not None else cookies_file()
    if not src.is_file():
        return []
    out = []
    try:
        content = src.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
        elif line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _sub, path_val, secure_val, exp_val, name, value = parts[:7]
        try:
            expires = float(exp_val)
        except ValueError:
            expires = 0.0
        out.append({
            "domain": domain,
            "path": path_val,
            "secure": secure_val.upper() == "TRUE",
            "expires": expires,
            "name": name,
            "value": value,
        })
    return out


def has_saved_session() -> bool:
    """¿Existe un cookies.txt guardado con una sesión válida de YouTube?"""
    return has_youtube_auth_cookies(parse_netscape_cookies())


def clear_session() -> None:
    """Borra las cookies exportadas y el perfil aislado de Chromium."""
    with _profile_lock:
        try:
            cookies_file().unlink(missing_ok=True)
        except OSError as e:
            logger.warning(f"No se pudo borrar cookies.txt de Chromium: {e}")
        pdir = profile_dir()
        if pdir.is_dir():
            shutil.rmtree(pdir, ignore_errors=True)


def install_chromium(on_status=None, is_cancelled=lambda: False) -> tuple[bool, str]:
    """Descarga el binario de Chromium mediante el driver de Playwright si aún no está instalado."""
    if not playwright_available():
        return False, "Playwright no está instalado en este entorno."
    if find_chromium_executable() is not None:
        return True, "Chromium ya está listo."
    if on_status:
        on_status("Descargando Chromium integrado (solo la primera vez)…")
    try:
        env = ensure_browsers_env()
        from playwright._impl._driver import compute_driver_executable
        driver_exec, driver_cli = compute_driver_executable()
        cmd = [str(driver_exec), str(driver_cli), "install", "chromium"]
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            creationflags=flags,
        )
        last_line = ""
        while proc.poll() is None:
            if is_cancelled():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return False, "Instalación de Chromium cancelada."
            if proc.stdout:
                line = proc.stdout.readline().strip()
                if line:
                    last_line = line
            else:
                time.sleep(0.1)
        if proc.stdout:
            rem = proc.stdout.read().strip()
            if rem:
                last_line = rem.splitlines()[-1]
        if proc.returncode != 0:
            logger.warning(f"Error instalando Chromium (código {proc.returncode}): {last_line}")
            return False, "No se pudo descargar Chromium. Revisa tu conexión a internet e inténtalo de nuevo."
        if find_chromium_executable() is None:
            return False, "Chromium terminó de instalarse pero no se encontró el ejecutable."
        return True, "Chromium listo."
    except Exception as e:
        logger.warning(f"No se pudo instalar Chromium: {e}")
        return False, "No se pudo preparar Chromium en este equipo."


def _launch_options(headless: bool) -> dict:
    opts = {
        "headless": headless,
        "channel": "chromium",
        "ignore_default_args": ["--enable-automation"],
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--no-first-run",
            "--no-default-browser-check",
        ],
        "locale": "es-ES",
    }
    if not headless:
        opts["viewport"] = None
    return opts


def _is_on_youtube(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except ValueError:
        return False
    return host == "youtube.com" or host.endswith(".youtube.com")


def refresh_cookies_from_profile() -> str:
    """Intenta leer y exportar la sesión guardada en el perfil aislado de Chromium sin abrir ventana."""
    if not playwright_available() or find_chromium_executable() is None:
        return MISSING
    pdir = profile_dir()
    if not pdir.is_dir():
        return NO_SESSION
    if not _profile_lock.acquire(blocking=False):
        return LOCKED
    try:
        ensure_browsers_env()
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(str(pdir), **_launch_options(headless=True))
            try:
                cookies = context.cookies()
                if has_youtube_auth_cookies(cookies):
                    save_cookies(cookies)
                    return OK
                return NO_SESSION
            finally:
                context.close()
    except PermissionError:
        return LOCKED
    except Exception as e:
        msg = str(e).lower()
        if "in use" in msg or "lock" in msg or "already running" in msg:
            return LOCKED
        logger.warning(f"No se pudo leer el perfil de Chromium: {type(e).__name__}: {e}")
        return FAILED
    finally:
        _profile_lock.release()


def check_session() -> str:
    """Comprueba si hay sesión de YouTube válida en Chromium integrado."""
    if not playwright_available():
        return MISSING
    if has_saved_session():
        return OK
    if find_chromium_executable() is None:
        return MISSING
    if profile_dir().is_dir():
        return refresh_cookies_from_profile()
    return NO_SESSION


def open_login_and_capture(on_status=None, is_cancelled=lambda: False, timeout_s: int = 600) -> tuple[str, str]:
    """Abre Chromium en una ventana visible para iniciar sesión en YouTube y exporta las cookies automáticamente."""
    if not playwright_available():
        return MISSING, "Playwright no está instalado en este entorno."
    if find_chromium_executable() is None:
        ok, msg = install_chromium(on_status=on_status, is_cancelled=is_cancelled)
        if not ok:
            return (NO_SESSION if is_cancelled() else FAILED), msg

    if not _profile_lock.acquire(blocking=False):
        return LOCKED, "Ya hay una ventana de Chromium abierta. Ciérrala antes de volver a intentarlo."

    pdir = profile_dir()
    pdir.mkdir(parents=True, exist_ok=True)
    last_valid_cookies = None
    try:
        if on_status:
            on_status("Abriendo Chromium…")
        ensure_browsers_env()
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(str(pdir), **_launch_options(headless=False))
            try:
                page = context.pages[0] if context.pages else context.new_page()
                initial = context.cookies()
                already_signed = has_youtube_auth_cookies(initial)
                if already_signed:
                    last_valid_cookies = initial
                    save_cookies(initial)

                try:
                    page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=30_000)
                except Exception as e:
                    logger.info(f"Aviso navegando a YouTube en Chromium: {e}")

                if on_status:
                    if already_signed:
                        on_status("Chromium abierto con tu sesión. Puedes cambiar de cuenta o cerrar la ventana al terminar.")
                    else:
                        on_status("Inicia sesión en YouTube en la ventana de Chromium. Se guardará sola al terminar.")

                deadline = time.monotonic() + timeout_s
                while time.monotonic() < deadline and not is_cancelled():
                    pages = list(context.pages)
                    if not pages:
                        break
                    active_page = pages[0]
                    try:
                        cookies = context.cookies()
                    except Exception:
                        break
                    if has_youtube_auth_cookies(cookies):
                        last_valid_cookies = cookies
                        save_cookies(cookies)
                        current_url = ""
                        try:
                            current_url = active_page.url or ""
                        except Exception:
                            pass
                        if not already_signed and _is_on_youtube(current_url):
                            if on_status:
                                on_status("Sesión detectada. Guardando conexión…")
                            try:
                                active_page.wait_for_timeout(1500)
                                final_cookies = context.cookies()
                                if has_youtube_auth_cookies(final_cookies):
                                    last_valid_cookies = final_cookies
                                    save_cookies(final_cookies)
                            except Exception:
                                pass
                            break
                    try:
                        active_page.wait_for_timeout(500)
                    except Exception:
                        break

                try:
                    if context.pages:
                        final_cookies = context.cookies()
                        if has_youtube_auth_cookies(final_cookies):
                            last_valid_cookies = final_cookies
                            save_cookies(final_cookies)
                except Exception:
                    pass
            finally:
                try:
                    context.close()
                except Exception:
                    pass

        if last_valid_cookies and has_youtube_auth_cookies(last_valid_cookies) and has_saved_session():
            return OK, "Listo: las descargas usarán tu cuenta de YouTube desde Chromium integrado."
        if is_cancelled():
            return NO_SESSION, "Inicio de sesión cancelado."
        return NO_SESSION, "No encuentro una sesión de YouTube en Chromium. Ábrelo, inicia sesión en tu cuenta y espera a volver a YouTube."
    except PermissionError:
        return LOCKED, "El perfil de Chromium está ocupado. Cierra la ventana de Chromium e inténtalo de nuevo."
    except Exception as e:
        logger.warning(f"Error durante el inicio de sesión en Chromium: {type(e).__name__}: {e}")
        return FAILED, "No se pudo abrir Chromium integrado. Inténtalo de nuevo."
    finally:
        _profile_lock.release()


class ChromiumLoginWorker(QThread):
    status = Signal(str)
    done = Signal(str, str)        # estado, mensaje

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        state, msg = open_login_and_capture(
            on_status=self.status.emit,
            is_cancelled=lambda: self._cancelled,
        )
        self.done.emit(state, msg)
