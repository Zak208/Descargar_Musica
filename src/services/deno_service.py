"""Deno: el intérprete de JavaScript que yt-dlp recomienda para YouTube (sin él faltan formatos y algún día fallarán canciones).

No va dentro del programa (ocupa mucho): se descarga una vez, en segundo plano, de su página oficial en GitHub. La versión y su
huella SHA-256 están escritas aquí, así que solo se acepta exactamente ese archivo. Si falta, las descargas funcionan como antes.
yt-dlp lo ejecuta sin acceso a tus archivos ni a la red.
"""
import hashlib
import logging
import os
import shutil
import subprocess
import sys
import zipfile

from PySide6.QtCore import QThread, Signal

from config import APP_DATA_DIR
from services import http

logger = logging.getLogger(__name__)

VERSION = "2.9.10"
URL = f"https://github.com/denoland/deno/releases/download/v{VERSION}/deno-x86_64-pc-windows-msvc.zip"
SHA256 = "a450f28de01bcad49005eb4a1963883e871c19a0a1f642292882e5d079f3482d"
NEED_FREE = 400 * 1024 * 1024

DENO_DIR = APP_DATA_DIR / "deno"
EXE = DENO_DIR / "deno.exe"
STAMP = DENO_DIR / "version.txt"          # se escribe al final: si falta, la instalación quedó a medias


def installed_version() -> str:
    try:
        return STAMP.read_text(encoding="ascii").strip() if EXE.is_file() else ""
    except (OSError, UnicodeDecodeError):
        return ""


def path() -> str | None:
    """El Deno del programa, o None (entonces yt-dlp busca por su cuenta si hay uno en el equipo)."""
    return str(EXE) if installed_version() else None


def ytdlp_options() -> dict:
    exe = path()
    return {"js_runtimes": {"deno": {"path": exe}}} if exe else {}


def needed() -> bool:
    if sys.platform != "win32" or os.environ.get("DESCARGADOR_SIN_DENO") or os.environ.get("SELFTEST_SIN_FFMPEG"):
        return False
    return installed_version() != VERSION


def install(is_cancelled=lambda: False) -> bool:
    """Descarga, comprueba y prueba Deno. Si algo falla no deja restos y se conserva el que hubiera."""
    archive, part = DENO_DIR / "deno.zip.part", DENO_DIR / "deno.part.exe"
    try:
        DENO_DIR.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(DENO_DIR).free < NEED_FREE:
            raise RuntimeError("no hay espacio suficiente en el disco")
        sha = hashlib.sha256()
        with http.get(URL, stream=True, timeout=30) as r, open(archive, "wb") as f:
            r.raise_for_status()
            for chunk in r.iter_content(chunk_size=128 * 1024):
                if is_cancelled():
                    return False
                f.write(chunk)
                sha.update(chunk)
        if sha.hexdigest() != SHA256:
            raise RuntimeError("la huella no coincide: se descarta el archivo")
        with zipfile.ZipFile(archive) as z, z.open("deno.exe") as source, open(part, "wb") as target:
            shutil.copyfileobj(source, target, 1024 * 1024)
        test = subprocess.run([str(part), "--version"], capture_output=True, text=True, timeout=60,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if test.returncode != 0 or f"deno {VERSION}" not in test.stdout:
            raise RuntimeError("no funciona en este equipo")
        os.replace(part, EXE)
        STAMP.write_text(VERSION, encoding="ascii")
        logger.info(f"Deno {VERSION} listo")
        return True
    except Exception as e:
        logger.warning(f"No se pudo preparar Deno (las descargas siguen como antes): {e}")
        return False
    finally:
        for leftover in (archive, part):
            try:
                leftover.unlink(missing_ok=True)
            except OSError:
                pass


class DenoWorker(QThread):
    done = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.is_cancelled = False

    def cancel(self):
        self.is_cancelled = True

    def run(self):
        self.setPriority(QThread.LowPriority)
        self.done.emit(install(lambda: self.is_cancelled))
