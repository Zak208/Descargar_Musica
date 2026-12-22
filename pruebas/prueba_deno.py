"""Deno (componente de yt-dlp): solo se acepta el archivo exacto, no deja restos y sin él todo sigue igual.
No descarga nada: la red se simula.  Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_deno.py"""
import hashlib
import io
import os
import sys
import types
import zipfile

import _aislar  # noqa: F401  (datos temporales: no se tocan los del usuario)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from services import deno_service as deno
from services.youtube_service import yt_access_options


def check(label, cond):
    print(("OK   " if cond else "FALLO"), label, flush=True)


buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("deno.exe", b"MZ falso")
DATA = buf.getvalue()


class Reply:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def raise_for_status(self):
        pass

    def iter_content(self, chunk_size=0):
        yield DATA[:50]
        yield DATA[50:]


def files():
    return sorted(p.name for p in deno.DENO_DIR.iterdir()) if deno.DENO_DIR.exists() else []


deno.http = types.SimpleNamespace(get=lambda *a, **k: Reply())
output = [0, f"deno {deno.VERSION} (stable)\n"]
runs = []
deno.subprocess = types.SimpleNamespace(CREATE_NO_WINDOW=0, run=lambda cmd, **k: runs.append(cmd) or types.SimpleNamespace(
    returncode=output[0], stdout=output[1]))

check("en las pruebas nunca se descarga", not deno.needed())
del os.environ["DESCARGADOR_SIN_DENO"]
check("si falta, hace falta", deno.needed() == (sys.platform == "win32"))
check("sin Deno, yt-dlp se usa como siempre", "js_runtimes" not in yt_access_options())
check("un archivo distinto se rechaza sin ejecutarlo y sin restos", not deno.install() and not runs and files() == [])
real_sha, deno.SHA256 = deno.SHA256, hashlib.sha256(DATA).hexdigest()
check("cancelar no deja restos", not deno.install(lambda: True) and files() == [])
output[0] = 1
check("si no funciona en el equipo, no se instala", not deno.install() and files() == [] and deno.path() is None)
output[0] = 0
check("el correcto queda instalado", deno.install() and files() == ["deno.exe", "version.txt"] and not deno.needed())
check("yt-dlp recibe su ruta, también al reintentar", all(
    yt_access_options(alternate=a)["js_runtimes"] == {"deno": {"path": str(deno.EXE)}} for a in (False, True)))
deno.STAMP.write_text("2.0.0", encoding="ascii")
check("una versión anterior se sustituye, pero mientras sirve", deno.needed() and deno.path() is not None)
deno.SHA256 = real_sha
check("si la nueva llega mal, se conserva la que había", not deno.install() and deno.path() is not None)
import yt_dlp
with yt_dlp.YoutubeDL({"quiet": True, **yt_access_options()}):
    check("yt-dlp acepta las opciones", True)
