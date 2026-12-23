"""Cuenta de YouTube: leer si hay sesión en el navegador (con un Firefox de mentira), y conectar y desconectar desde Ajustes."""
import os
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

import _aislar  # noqa: F401  (datos aparte: nunca toca los tuyos)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
TMP = Path(tempfile.mkdtemp(prefix="cuenta_yt_"))
os.environ["APPDATA"] = str(TMP / "Roaming")            # donde se buscan los navegadores en esta prueba
os.environ["LOCALAPPDATA"] = str(TMP / "Local")

from PySide6.QtWidgets import QApplication, QLabel

app = QApplication([])
app.setStyle("Fusion")
from ui.fonts import load_app_fonts

load_app_fonts(app)                                     # con la letra real, para que las medidas valgan

from config import load_settings, set_setting
from services import youtube_account as acc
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


def fake_firefox(cookies):
    folder = TMP / "Roaming" / "Mozilla" / "Firefox" / "Profiles" / "prueba.default-release"
    folder.mkdir(parents=True, exist_ok=True)
    db = folder / "cookies.sqlite"
    db.unlink(missing_ok=True)
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE moz_cookies (id INTEGER PRIMARY KEY, originAttributes TEXT DEFAULT '', name TEXT, value TEXT, host TEXT, "
                "path TEXT, expiry INTEGER, isSecure INTEGER)")
    con.executemany("INSERT INTO moz_cookies (name, value, host, path, expiry, isSecure) VALUES (?, 'x', ?, '/', ?, 1)",
                    [(n, h, int(time.time()) + 9999) for n, h in cookies])
    con.commit()
    con.close()


SIGNED = [("LOGIN_INFO", ".youtube.com"), ("SAPISID", ".youtube.com")]

# ---------------------------------------------------------------- leer la sesión
check("sin Firefox instalado se dice que falta", acc.check_session("firefox") == acc.MISSING)
fake_firefox([("VISITOR_INFO1_LIVE", ".youtube.com")])
check("haber visitado YouTube no es tener sesión", acc.check_session("firefox") == acc.NO_SESSION)
fake_firefox([(n, ".otra-web.com") for n, _h in SIGNED])
check("una sesión de otra web no cuenta", acc.check_session("firefox") == acc.NO_SESSION)
fake_firefox(SIGNED)
check("con la sesión iniciada, se reconoce", acc.check_session("firefox") == acc.OK)
check("un navegador desconocido no se intenta leer", acc.check_session("raro") == acc.MISSING and acc.ytdlp_spec("raro") is None)
spec = acc.ytdlp_spec("opera_gx")
check("Opera GX se lee como Opera, en su propia carpeta", spec[0] == "opera" and spec[1].endswith("Opera GX Stable"))
check("los avisos de cada estado son distintos", len({acc.explain("firefox", s) for s in (acc.OK, acc.MISSING, acc.LOCKED, acc.NO_SESSION)}) == 4)
check("si un día no se puede leer la sesión, el error dice dónde arreglarlo", all("Ajustes → YouTube" in friendly_error(e) for e in (
    'could not find firefox cookies database in "C:\\x"', "Could not copy Chrome cookie database. See https://github.com/yt-dlp/yt-dlp/issues/7271",
    "Failed to decrypt with DPAPI")))
BOT = "Sign in to confirm you’re not a bot. Use --cookies-from-browser or --cookies for the authentication."
check("y el bloqueo de YouTube se sigue explicando como bloqueo", "Ajustes → YouTube" not in friendly_error(BOT))

# ---------------------------------------------------------------- Ajustes
from ui.main_window import MainWindow

w = MainWindow()
w.audio_output.setVolume(0)
w.resize(1360, 860)
w.show()
pump(1)
sd = w.settings_dialog
sd.open()
sd.show_section("youtube")
pump(0.3)
check("cada sección tiene su página y su botón", sd.pages.count() == len(sd.nav_buttons) == len(sdm.SECTIONS))
check("al principio se descarga como invitado", "invitado" in sd.lbl_account.text() and sd.btn_disconnect.isHidden())
check("Chromium integrado se ofrece primero y Firefox también está siempre",
      sd.cookies_combo.itemData(0) == acc.CHROMIUM_KEY and sd.cookies_combo.findData("firefox") >= 0)
check("elegir un navegador no conecta nada por sí solo", load_settings().get("cookies_browser", "") == "")
sd.cookies_combo.setCurrentIndex(sd.cookies_combo.findData("firefox"))


def connect():
    sd.btn_connect.click()
    end = time.time() + 15
    while sd._account_worker is not None and time.time() < end:
        pump(0.05)


fake_firefox([])
connect()
check("sin sesión no se conecta y se explica", not load_settings().get("cookies_browser") and "No encuentro" in sd.lbl_account_result.text()
      and sd.btn_connect.isEnabled())
resumed = []
w.resume_batch = lambda: resumed.append(1)
w.batch_blocked = True
fake_firefox(SIGNED)
connect()
check("con sesión, queda conectada", load_settings()["cookies_browser"] == "firefox" and "Firefox" in sd.lbl_account.text()
      and not sd.btn_disconnect.isHidden())
check("y las canciones que esperaban se prueban ya", resumed == [1])
check("las descargas usan esa cuenta", yt_access_options()["cookiesfrombrowser"] == ("firefox",))
check("solo se guarda el nombre del navegador, no la sesión", not any("SAPISID" in str(v) for v in load_settings().values()))
sd.btn_disconnect.click()
check("se puede desconectar", "cookiesfrombrowser" not in yt_access_options() and "invitado" in sd.lbl_account.text())
w.batch_blocked = False

# ---------------------------------------------------------------- tamaño: nada cortado, ni en ventanas pequeñas
for size in ((1576, 854), (1000, 640)):
    w.resize(*size)
    pump(0.4)
    cut = []
    for i in range(len(sdm.SECTIONS)):
        sd.show_section(i)
        pump(0.1)
        page = sd.pages.currentWidget()
        if page.widget().minimumSizeHint().width() > page.viewport().width():
            cut.append(f"{sdm.SECTIONS[i][0]} {page.widget().minimumSizeHint().width()}>{page.viewport().width()}")
        cut += [lbl.text() for lbl in page.findChildren(QLabel) if lbl.isVisible() and not lbl.wordWrap()
                and lbl.width() < lbl.sizeHint().width()]
    check(f"a {size[0]}×{size[1]} cabe todo ({cut})", not cut and sd.width() <= w.width() and sd.height() <= w.height())
    check("y el menú se lee entero o va en iconos", all(not b.text() or b.width() >= b.sizeHint().width() for b in sd.nav_buttons))

sd.accept()
w.open_settings = lambda section=None: resumed.append(section)
w.show_downloads_panel()
w.batch_blocked, w.batch_queue = True, [{"id": "a", "title": "Una"}]
w.downloads_panel.refresh_queue()
check("con YouTube frenando, el panel ofrece usar una cuenta", not w.downloads_panel.queue_account.isHidden())
pump(0.5)
check("con sus tres botones enteros", all(b.width() >= b.sizeHint().width() for b in (
    w.downloads_panel.queue_toggle, w.downloads_panel.queue_cancel, w.downloads_panel.queue_account)))
w.downloads_panel.queue_account.click()
check("y lleva a Ajustes → YouTube", resumed[-1] == "youtube")
set_setting("cookies_browser", "firefox")
w.downloads_panel.refresh_queue()
check("si ya hay cuenta, no se ofrece otra vez", w.downloads_panel.queue_account.isHidden())
print("FIN", flush=True)
os._exit(0)
