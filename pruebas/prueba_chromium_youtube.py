"""Chromium integrado (Playwright): perfil aislado, exportación Netscape cookies.txt, carga real en yt-dlp y flujo en Ajustes."""
import os
import sys
import time
from pathlib import Path

import _aislar  # noqa: F401  (datos aparte: nunca toca los tuyos)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication, QLabel

app = QApplication([])
app.setStyle("Fusion")
from ui.fonts import load_app_fonts

load_app_fonts(app)

from config import load_settings
from services import chromium_session as cs
from services import youtube_account as acc
from services import youtube_gate as gate
from services import ytdlp_loader
from services.youtube_service import yt_access_options
from ui import settings_dialog as sdm
from ui.friendly import friendly_error


def check(name, ok):
    print(("OK   " if ok else "FALLO"), name, flush=True)


def pump(secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


FUTURE = int(time.time()) + 86400
PAST = int(time.time()) - 3600

# ---------------------------------------------------------------- 1. Binario y Playwright
check("Playwright está disponible", cs.playwright_available())
exe = cs.find_chromium_executable()
check("Chromium de Playwright está instalado", exe is not None and exe.is_file() and cs.is_browser_installed())
check("youtube_account reconoce Chromium como instalado", acc.installed(acc.CHROMIUM_KEY))

# ---------------------------------------------------------------- 2. Cookies Netscape y validación
raw_cookies = [
    {"domain": ".youtube.com", "path": "/", "secure": True, "expires": FUTURE, "name": "LOGIN_INFO", "value": "tok_login_123"},
    {"domain": ".youtube.com", "path": "/", "secure": True, "expires": FUTURE, "name": "SAPISID", "value": "tok_sapisid_456"},
    {"domain": ".youtube.com", "path": "/", "secure": True, "expires": PAST, "name": "EXPIRED_KEY", "value": "vieja"},
    {"domain": ".google.com", "path": "/", "secure": True, "expires": FUTURE, "name": "SID", "value": "google_sid"},
    {"domain": ".ejemplo-ajeno.com", "path": "/", "secure": True, "expires": FUTURE, "name": "SECRET", "value": "no_guardar"},
]

check("reconoce cookies de sesión válidas", cs.has_youtube_auth_cookies(raw_cookies))
check("sin SAPISID/1PAPISID/3PAPISID no cuenta como sesión", not cs.has_youtube_auth_cookies([raw_cookies[0]]))
check("cookies caducadas no cuentan como sesión", not cs.has_youtube_auth_cookies([
    {**raw_cookies[0], "expires": PAST},
    {**raw_cookies[1], "expires": PAST},
]))

saved_path = cs.save_cookies(raw_cookies)
content = saved_path.read_text(encoding="utf-8")
check("se guarda cookies.txt en formato Netscape", content.startswith("# Netscape HTTP Cookie File"))
check("filtra dominios ajenos y cookies caducadas", "ejemplo-ajeno.com" not in content and "EXPIRED_KEY" not in content)
check("conserva cookies de YouTube y Google", "LOGIN_INFO\ttok_login_123" in content and "google_sid" in content)
check("has_saved_session detecta la sesión guardada", cs.has_saved_session())

# También lee archivos reescritos con #HttpOnly_ (como puede hacer yt-dlp)
saved_path.write_text(
    "# Netscape HTTP Cookie File\n"
    f"#HttpOnly_.youtube.com\tTRUE\t/\tTRUE\t{FUTURE}\tLOGIN_INFO\thttponly_tok\n"
    f".youtube.com\tTRUE\t/\tTRUE\t{FUTURE}\t__Secure-3PAPISID\tsec_tok\n",
    encoding="utf-8",
)
check("parse_netscape_cookies soporta prefijo #HttpOnly_", cs.has_saved_session())
check("el error de carga de cookies guía a Ajustes → YouTube", "Ajustes → YouTube" in friendly_error("failed to load cookies"))

# ---------------------------------------------------------------- 3. Integración real con yt-dlp
cs.save_cookies(raw_cookies)
yt = ytdlp_loader.get()
with yt.YoutubeDL({"cookiefile": str(cs.cookies_file()), "quiet": True}) as ydl:
    loaded_names = {c.name for c in ydl.cookiejar if c.domain.lstrip(".").endswith("youtube.com")}
check("yt-dlp carga correctamente el cookies.txt generado", {"LOGIN_INFO", "SAPISID"} <= loaded_names)

# ---------------------------------------------------------------- 4. Prueba real con navegador Chromium (Playwright)
cs.clear_session()
check("clear_session borra cookies.txt y el perfil", not cs.cookies_file().exists() and not cs.profile_dir().exists())
check("sin sesión guardada ni perfil, check_session devuelve NO_SESSION", cs.check_session() == cs.NO_SESSION)

from playwright.sync_api import sync_playwright

pdir = cs.profile_dir()
pdir.mkdir(parents=True, exist_ok=True)
with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(str(pdir), headless=True)
    ctx.add_cookies([
        {"name": "LOGIN_INFO", "value": "real_chromium_login", "domain": ".youtube.com", "path": "/", "secure": True, "expires": FUTURE},
        {"name": "__Secure-1PAPISID", "value": "real_chromium_1p", "domain": ".youtube.com", "path": "/", "secure": True, "expires": FUTURE},
        {"name": "VISITOR_INFO1_LIVE", "value": "vis_real", "domain": ".youtube.com", "path": "/", "secure": True, "expires": FUTURE},
    ])
    ctx.close()

check("refresh_cookies_from_profile extrae la sesión real desde el perfil Chromium", cs.refresh_cookies_from_profile() == cs.OK)
check("y genera un cookies.txt válido leído por yt-dlp", cs.has_saved_session())
with yt.YoutubeDL({"cookiefile": str(cs.cookies_file()), "quiet": True}) as ydl:
    real_names = {c.name for c in ydl.cookiejar if c.domain.lstrip(".").endswith("youtube.com")}
check("yt-dlp lee las cookies extraídas del perfil real de Chromium",
      {"LOGIN_INFO", "__Secure-1PAPISID", "VISITOR_INFO1_LIVE"} <= real_names)

# ---------------------------------------------------------------- 5. Flujo completo en la ventana de Ajustes
from ui.main_window import MainWindow

w = MainWindow()
w.audio_output.setVolume(0)
w.resize(1360, 860)
w.show()
pump(0.8)
sd = w.settings_dialog
sd.open()
sd.show_section("youtube")
pump(0.3)

check("Chromium integrado es la opción por defecto", sd.cookies_combo.currentData() == acc.CHROMIUM_KEY)
check("el botón muestra «Abrir Chromium» cuando está instalado", sd.btn_open_youtube.text() == "Abrir Chromium")

# Simulamos que YouTube tenía una pausa activa y conectamos desde el perfil real de Chromium
gate.note_block()
check("antes de conectar había pausa activa", gate.blocked())
resumed = []
w.resume_batch = lambda: resumed.append(1)
w.batch_blocked = True

sd.btn_connect.click()
end = time.time() + 15
while sd._account_worker is not None and time.time() < end:
    pump(0.05)

check("conectar con Chromium guarda cookies_browser='chromium'", load_settings().get("cookies_browser") == acc.CHROMIUM_KEY)
check("la etiqueta indica conexión con Chromium integrado", "Chromium" in sd.lbl_account.text() and not sd.btn_disconnect.isHidden())
check("al conectar se libera la pausa para reintentar y se reanuda el lote", not gate.blocked() and resumed == [1])

opts = yt_access_options()
check("yt_access_options usa cookiefile apuntando a cookies.txt", opts.get("cookiefile") == str(cs.cookies_file()))
check("con cuenta Chromium no fuerza cliente android", "extractor_args" not in opts)
check("y no usa cookiesfrombrowser", "cookiesfrombrowser" not in opts)

# Comprobar que nada se corta con «Conectada con Chromium integrado» en ventana grande y pequeña
for size in ((1576, 854), (1000, 640)):
    w.resize(*size)
    pump(0.3)
    sd.show_section("youtube")
    pump(0.1)
    page = sd.pages.currentWidget()
    cut = [lbl.text() for lbl in page.findChildren(QLabel) if lbl.isVisible() and not lbl.wordWrap()
           and lbl.width() < lbl.sizeHint().width()]
    check(f"YouTube conectado con Chromium cabe a {size[0]}×{size[1]} ({cut})", not cut)

# Desconectar borra sesión y perfil
sd.btn_disconnect.click()
pump(0.1)
check("al desconectar se vuelve a invitado y se limpia la sesión de Chromium",
      not load_settings().get("cookies_browser")
      and "invitado" in sd.lbl_account.text()
      and not cs.cookies_file().exists()
      and "cookiefile" not in yt_access_options())

print("FIN", flush=True)
os._exit(0)
