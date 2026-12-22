"""Recorre las pantallas principales con la ventana estrecha y la ancha y comprueba que ningún texto se corta y que nada se
sale por la derecha. No usa internet.

    venv\\Scripts\\python.exe pruebas\\prueba_aspecto.py
"""
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["PYTHONUTF8"] = "1"
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
import _aislar  # noqa: E402,F401  (los datos de verdad no se tocan)

from PySide6.QtGui import QColor, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QScrollArea, QWidget  # noqa: E402

app = QApplication([])
app.setStyle("Fusion")                  # con otro estilo y otra letra las medidas no valen
from ui.fonts import load_app_fonts  # noqa: E402

load_app_fonts(app)
from config import update_settings  # noqa: E402

update_settings(first_run_done=True, volume=0, discord_rpc=False, notify_track_change=False)
from services.playlist_service import PlaylistService  # noqa: E402
from ui.controls import GlowCover  # noqa: E402
from ui.dj_components import DjEnvironmentBar, DjRearPanelDialog  # noqa: E402
from ui.emptystate import EmptyState  # noqa: E402
from ui.lyric_line import LyricLine  # noqa: E402
from ui.main_window import MainWindow  # noqa: E402
from ui.pages import Page  # noqa: E402
from ui.party_page import PartyPage  # noqa: E402
from ui.settings_dialog import SettingsDialog  # noqa: E402
from ui.spotify_views import AlbumCard, HorizontalCarouselScrollArea  # noqa: E402
from ui.widgets import ElidedLabel, StatusLabel  # noqa: E402

LONG = "Un nombre larguísimo que no cabe en ninguna parte (feat. Alguien Más) [Versión acústica en directo]"
ok = bad = 0


def check(name, cond, detail=""):
    global ok, bad
    ok, bad = ok + bool(cond), bad + (not cond)
    print(f"  {'OK ' if cond else 'MAL'} {name}" + ("" if cond else f" · {detail}"))


def pump(seconds=0.25):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


def problems(root) -> list:
    out = []
    for x in [root, *root.findChildren(QWidget)]:
        if not x.isVisible() or x.visibleRegion().isEmpty() or isinstance(x, (ElidedLabel, LyricLine)):
            continue
        if isinstance(x, HorizontalCarouselScrollArea):
            continue                    # las filas de tarjetas se desplazan de lado a propósito
        if isinstance(x, QScrollArea) and x.widget():
            if x.widget().width() > x.viewport().width() + 1:
                out.append(f"se sale {x.widget().width()} de {x.viewport().width()} en {type(x.parentWidget()).__name__}")
        elif isinstance(x, QLabel) and x.text() and x.pixmap().isNull():
            if x.wordWrap():
                if x.heightForWidth(x.width()) > x.height() + 2:
                    out.append(f"alto de «{x.text()[:40]}»")
            elif x.minimumSizeHint().width() > x.width() + 1:
                out.append(f"ancho de «{x.text()[:40]}»")
        elif isinstance(x, QPushButton) and x.text():
            if x.sizeHint().width() > x.width() + 1 or x.sizeHint().height() > x.height() + 4:
                out.append(f"botón «{x.text()[:40]}»")
    return out


w = MainWindow()
w.network.set_forced_offline(True)
w.show()
w.resize(920, 720)
pump(1.5)                               # que acabe de colocarse
pid = PlaylistService.create_playlist(LONG)
PlaylistService.add_track_to_playlist(pid, {"id": "z1", "title": LONG, "uploader": LONG, "duration_secs": 3725,
                                            "url": "https://www.youtube.com/watch?v=x"})
for size in ((920, 720), (1200, 760), (1576, 854)):
    print(f"--- Ventana de {size[0]}×{size[1]}")
    w.resize(*size)
    for name, go in (("el inicio sin conexión", lambda: w.switch_to_page(Page.HOME)), ("la lista", lambda: w.open_playlist_page(pid)),
                     ("Mis descargas", lambda: w.open_list("downloads")), ("la mesa DJ", w.open_dj_page),
                     ("la mesa DJ con todo", lambda: w.page_dj._show_advanced(True)),
                     ("la fiesta", w.open_party_page)):
        go()
        pump(0.5)
        found = problems(w)
        check(f"{name}: nada cortado", not found, "; ".join(found[:4]))
        if name.endswith("todo"):
            w.page_dj._show_advanced(False)
w.open_playlist_page(PlaylistService.create_playlist("Vacía"))
pump(1)
empty = next((e for e in w.findChildren(EmptyState) if e.isVisible()), None)
check("la lista vacía no escribe encima del dibujo", empty is not None
      and empty.message.geometry().top() >= empty.art.geometry().bottom())
w.hide()

print("--- Piezas sueltas")
party = PartyPage()
for size in ((540, 520), (1100, 900)):
    party.resize(*size)
    party.show()
    pump()
    check(f"la fiesta a {size[0]}×{size[1]}", not problems(party), problems(party)[:3])
party.hide()
bar = DjEnvironmentBar()
for width in (500, 1000):
    bar.resize(width, 80)
    bar.show()
    pump(0.1)
    check(f"los atajos de cabina a {width}", not problems(bar), problems(bar)[:3])
bar.hide()
rear = DjRearPanelDialog()
rear.show()
pump()
check("el panel de conexiones no monta un texto sobre otro", not problems(rear) and not any(
    b.text() for b in rear._connector_buttons.values()), problems(rear)[:3])
rear.close()
settings = SettingsDialog(w)
check("los ajustes se construyen", bool(settings.pages))
card = AlbumCard({"name": LONG, "year": "2024", "total_tracks": 12, "images": []})
card.show()
pump(0.1)
check("un álbum de título largo no tapa su portada", all(
    lbl.geometry().top() >= card.cover_label.geometry().bottom() for lbl in card.findChildren(ElidedLabel)))
card.hide()
cover = GlowCover(200)
pix = QPixmap(60, 60)
pix.fill(QColor("#FF0000"))
cover.set_glow(pix)
image = cover._glow.toImage()
middle = image.height() // 2
alphas = [image.pixelColor(x, middle).alpha() for x in range(cover.PAD)]
check("la luz de la portada se apaga poco a poco", alphas[0] < 20 and alphas == sorted(alphas)
      and max(b - a for a, b in zip(alphas, alphas[1:])) < 40, alphas)
status = StatusLabel("hola")
status.setText("")
check("un mensaje vacío no deja hueco", status.isHidden())

from services import mix_planner  # noqa: E402

chorus = {"chorus": [(30.0, 50.0)], "voice": [(30.0, 50.0)]}
plan = mix_planner.plan_fade({"song_map": chorus, "duration_s": 180.0}, {"song_map": chorus})
check("sin saber lo que dura la que entra, la mezcla se planifica igual", plan is not None)

print(f"\n{ok} bien, {bad} mal")
sys.stdout.flush()
os._exit(1 if bad else 0)
