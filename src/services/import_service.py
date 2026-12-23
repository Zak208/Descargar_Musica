"""Importar música propia (compras, discos, otro equipo): se copia a la carpeta de música en segundo plano, sin tocar los
originales, sin pisar nada y sin repetir lo que ya se importó."""
import filecmp
import logging
import os
import shutil

from PySide6.QtCore import QThread, Signal

from services.library_service import AUDIO_EXTS, build_item, read_basic_tags
from services.metadata_service import MetadataService

logger = logging.getLogger(__name__)

MAX_FILES = 3000
TAGGABLE = (".mp3", ".m4a", ".flac")            # formatos en los que la aplicación sabe guardar artista, álbum y portada


def collect_audio(paths: list) -> list:
    """Archivos de audio de una mezcla de archivos y carpetas (con sus subcarpetas), sin repetir."""
    found = {}
    for path in paths:
        if os.path.isdir(path):
            for root, _dirs, names in os.walk(path):
                for name in sorted(names):
                    if name.lower().endswith(AUDIO_EXTS):
                        full = os.path.join(root, name)
                        found.setdefault(os.path.normcase(os.path.abspath(full)), full)
        elif os.path.isfile(path) and path.lower().endswith(AUDIO_EXTS):
            found.setdefault(os.path.normcase(os.path.abspath(path)), path)
    return list(found.values())[:MAX_FILES]


def _length(path: str) -> float:
    try:
        import mutagen
        return float(getattr(getattr(mutagen.File(path), "info", None), "length", 0) or 0)
    except Exception:
        return 0.0


def same_song(a: str, b: str) -> bool:
    """¿Es el mismo archivo, aunque a uno se le hayan completado los datos después de importarlo?"""
    try:
        if os.path.getsize(a) == os.path.getsize(b) and filecmp.cmp(a, b, shallow=False):
            return True
    except OSError:
        return False
    length = _length(a)
    return length > 0 and abs(length - _length(b)) < 0.005


def _target(folder: str, src: str) -> str | None:
    """Ruta libre para copiar `src`, o None si esa canción ya está en la carpeta."""
    stem, ext = os.path.splitext(os.path.basename(src))
    target, n = os.path.join(folder, stem + ext), 2
    while os.path.exists(target):
        if same_song(src, target):
            return None
        target = os.path.join(folder, f"{stem} ({n}){ext}")
        n += 1
    return target


def copy_into(folder: str, files: list, on_progress=None, is_cancelled=lambda: False, failed: list | None = None) -> list:
    """Copia los archivos a la carpeta de música y devuelve las rutas nuevas. Los que no se pueden copiar van a `failed`."""
    os.makedirs(folder, exist_ok=True)
    base = os.path.normcase(os.path.abspath(folder)) + os.sep
    copied = []
    for i, src in enumerate(files, 1):
        if is_cancelled():
            break
        tmp = None
        try:
            if not os.path.normcase(os.path.abspath(src)).startswith(base):       # si no, ya está en tu música
                target = _target(folder, src)
                if target:
                    tmp = target + ".importando"        # con otro nombre hasta acabar: la biblioteca no ve copias a medias
                    shutil.copyfile(src, tmp)           # con la fecha de hoy: así sale en «añadidas esta semana»
                    os.replace(tmp, target)
                    copied.append(target)
        except OSError as e:
            logger.warning(f"No se pudo importar un archivo: {type(e).__name__}")
            if failed is not None:
                failed.append(src)
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        if on_progress:
            on_progress(i, len(files))
    return copied


def incomplete_items(paths: list) -> list:
    """Canciones importadas a las que les falta artista, álbum o portada y en las que se pueden guardar."""
    from services.tag_fixer import needs_fixing
    out = []
    for path in paths:
        if not path.lower().endswith(TAGGABLE):
            continue
        try:
            item = build_item(path, os.path.getmtime(path), read_basic_tags(path))
        except OSError:
            continue
        no_cover = not MetadataService.read_metadata(path)["has_cover"]
        if no_cover or needs_fixing(item):
            out.append(dict(item, no_cover=no_cover))
    return out


class ImportWorker(QThread):
    progress = Signal(int, int)
    done = Signal(list, list, list)             # rutas nuevas, canciones con datos incompletos, archivos que fallaron

    def __init__(self, folder: str, files: list, parent=None):
        super().__init__(parent)
        self.folder, self.files = folder, list(files)
        self.is_cancelled = False

    def cancel(self):
        self.is_cancelled = True

    def run(self):
        copied, items, failed = [], [], []
        try:
            copied = copy_into(self.folder, self.files, self.progress.emit, lambda: self.is_cancelled, failed)
            items = incomplete_items(copied)
        except Exception as e:                  # por ejemplo, la carpeta de música está en un disco desconectado
            logger.error(f"Error importando música: {e}")
            failed = failed or self.files
        self.done.emit(copied, items, failed)
