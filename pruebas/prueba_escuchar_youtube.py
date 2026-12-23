"""«Escuchar en YouTube»: abre la canción en el navegador, y nada llama a YouTube mientras dura la pausa. No usa internet ni
abre ningún navegador.
Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_escuchar_youtube.py"""
import os
import sys
import time

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import _aislar  # noqa: F401  (datos temporales: no se tocan los del usuario)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from PySide6.QtWidgets import QApplication, QMenu

app = QApplication([])
app.setStyle("Fusion")
from ui.fonts import load_app_fonts

load_app_fonts(app)
from config import update_settings

update_settings(first_run_done=True, volume=0, discord_rpc=False, notify_track_change=False)
from services import spotify_service, youtube_gate as gate, youtube_service
from services.free_music import FILES
from services.youtube_service import SearchWorker, youtube_page


def check(label, cond):
    print(("OK   " if cond else "FALLO"), label, flush=True)


def wait(cond, seconds=5.0):
    end = time.time() + seconds
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.01)
    return cond()


# ---- dirección que se abre
SONG = {"id": "1", "title": "Esperando", "uploader": "Nil Moliner", "url": "ytsearch1:Nil Moliner Esperando",
        "duration_secs": 173, "duration_str": "2:53", "album": "Hijos de la Tierra"}
PAGE = "https://www.youtube.com/results?search_query="
check("canción del catálogo: se abre su búsqueda", youtube_page(SONG) == PAGE + "Nil+Moliner+Esperando")
check("vídeo conocido: se abre el vídeo", youtube_page({"url": "https://www.youtube.com/watch?v=abc"}).endswith("watch?v=abc")
      and youtube_page({"url": "youtu.be/abc"}) == "https://youtu.be/abc")
check("símbolos y tildes no rompen la dirección", youtube_page({"title": "Tú & yo #1?", "uploader": "Ñ"}) == PAGE + "%C3%91+T%C3%BA+%26+yo+%231%3F")
check("otra dirección cualquiera nunca se abre", youtube_page({"url": "file:///C:/x.exe", "title": "a"}) == PAGE + "a"
      and youtube_page({"url": "https://malo.com/youtube.com/x", "title": "a"}) == PAGE + "a")

# ---- la búsqueda respeta la pausa
calls = []


class FakeYDL:
    fail = False

    def __init__(self, _opts):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False

    def extract_info(self, target, download=False):
        calls.append(target)
        if FakeYDL.fail:
            raise RuntimeError("Sign in to confirm you’re not a bot")
        return {"entries": [{"id": "v", "title": "De YouTube", "duration": 60}]}


youtube_service._yt = lambda: type("Y", (), {"YoutubeDL": FakeYDL})
tracks = [{"title": f"T{i}", "artist": "Ana", "search_query": f"Ana - T{i}", "thumbnail": ""} for i in range(5)]
spotify_service.get_spotify_collection_tracks = lambda _u: {"tracks": tracks}
spotify_service.get_spotify_track_info = lambda _u: tracks[0]
LIST, ONE = "https://open.spotify.com/playlist/abc", "https://open.spotify.com/track/abc"


def search(query):
    calls.clear()
    found, errors = [], []
    worker = SearchWorker(query)
    worker.results_ready.connect(found.extend)
    worker.error_occurred.connect(errors.append)
    worker.run()
    return found, errors


found, _ = search(LIST)
check("sin pausa, la lista de Spotify se busca como siempre", len(calls) == 5 and len(found) == 5)
FakeYDL.fail = True
found, _ = search(LIST)
check("si YouTube frena a mitad de la lista, no se insiste y salen todas", len(calls) == 1 and gate.blocked()
      and [i["title"] for i in found] == [f"T{i}" for i in range(5)])
found, _ = search(LIST)
check("en pausa, la lista de Spotify sale sin llamar a YouTube", not calls and len(found) == 5
      and found[0]["url"] == "ytsearch1:Ana - T0" and len({i["id"] for i in found}) == 5)
found, _ = search(ONE)
check("en pausa, una canción de Spotify también", not calls and found[0]["title"] == "T0")
for text, query in (("un enlace", "https://www.youtube.com/watch?v=abc"), ("un texto", "algo raro")):
    found, errors = search(query)
    check(f"en pausa, {text} no llama a YouTube y se explica", not calls and not found and "youtube en pausa" in errors[0])

# ---- ventana
from ui import downloads_mixin, downloads_panel, lists_mixin
from ui.main_window import MainWindow
from ui.song_card import SongResultCard

opened = []


class FakeServices:
    answer = True

    @staticmethod
    def openUrl(url):
        opened.append(url.toString())
        return FakeServices.answer


downloads_mixin.QDesktopServices = FakeServices
shots = os.environ.get("CAPTURAS")
w = MainWindow()
w.resize(1180, 760)
w.show()
wait(lambda: False, 0.5)
w.is_offline = lambda: False
told = []
real_notify, w.notify = w.notify, lambda text, *a, **k: told.append(text)
paused = []
w.is_playing_now = lambda: True
real_pause, w.player.pause = w.player.pause, lambda: paused.append(1)

other = dict(SONG, id="2", title="VANUATU", uploader="Espi", url="ytsearch1:Espi VANUATU")
free = {"id": "3", "title": "Libre", "uploader": "Ana", "url": FILES + "d/1.mp3", "duration_secs": 60, "duration_str": "1:00"}
w._q, w._filter, w._direct_mode = "nil", "all", False
w._res = {"artists": [], "albums": [], "tracks": [SONG, other, free]}
w.stacked_widget.setCurrentIndex(1)
w._render_results()
wait(lambda: False, 0.8)
cards = {c.item_info["id"]: c for c in w.results_container.findChildren(SongResultCard)}
check("cada canción sin descargar tiene el botón", not cards["1"].listen_btn.isHidden() and cards["1"].open_folder_btn.isHidden())
check("la música libre no lo tiene", cards["3"].listen_btn.isHidden())
cards["1"].listen_btn.click()
check("el botón abre la búsqueda de esa canción", len(opened) == 1 and opened[0].startswith(PAGE) and "Esperando" in opened[0])
check("y calla la música de la aplicación", paused == [1] and "navegador" in told[-1])
FakeServices.answer = False
cards["1"].listen_btn.click()
check("si no hay navegador, se dice y la música sigue", paused == [1] and "No se pudo" in told[-1])
FakeServices.answer = True
hint = w.status_label.text()
check("con YouTube en pausa se explican las dos salidas", "navegador" in hint and "Música libre" in hint)
for width in (1180, 800):
    w.resize(width, 760)
    wait(lambda: False, 0.4)
    view = w.scroll_area.viewport()
    check(f"nada se sale por la derecha ({width} px)", all(
        c.mapTo(view, c.rect().topRight()).x() <= view.width() for c in cards.values()))
    check(f"los botones secundarios caben ({width} px)", all(
        b.geometry().right() < c.hover_actions.width() and b.x() >= 0
        for c in cards.values() for b in (c.heart_btn, c.menu_btn, c.listen_btn) if not b.isHidden()))
    if shots:
        w.grab().save(os.path.join(shots, f"escuchar_{width}.png"))
cards["2"].worker = type("W", (), {"is_cancelled": False})()
cards["2"].download_finished({"success": True, "mp3_path": "x.mp3"})
check("al descargarla, el botón deja su sitio al de la carpeta", cards["2"].listen_btn.isHidden() and not cards["2"].open_folder_btn.isHidden())

names = []


class FakeMenu(QMenu):
    def exec(self, *_a):
        names.append([a.text() for a in self.actions()])


lists_mixin.QMenu = downloads_panel.QMenu = FakeMenu
w.open_track_menu(dict(SONG), None)
w.open_track_menu(dict(free), None)
check("está en el menú de la canción, salvo en la música libre", "Escuchar en YouTube" in names[0] and "Escuchar en YouTube" not in names[1])

# ---- panel de descargas
w.resize(1180, 760)
panel = w.downloads_panel
w.quick_download(dict(SONG))
w.show_downloads_panel()
wait(lambda: False, 0.6)
check("en la cola parada se ofrece escucharla", panel.queue_listen.isVisible())
check("el botón cabe entero", panel.queue_listen.width() >= panel.queue_listen.sizeHint().width()
      and panel.queue_listen.mapTo(panel, panel.queue_listen.rect().bottomRight()).y() < panel.height() - 10)
if shots:
    w.grab().save(os.path.join(shots, "escuchar_panel.png"))
opened.clear()
panel.queue_listen.click()
check("con una sola canción se abre sin preguntar", len(opened) == 1 and "Esperando" in opened[0])
w.quick_download(dict(other))
opened.clear(), names.clear()
panel.queue_listen.click()
check("con varias se elige cuál", not opened and names == [["Nil Moliner - Esperando", "Espi - VANUATU"]])
w.batch_blocked = False
panel.refresh_queue()
check("si la cola no espera a YouTube, no aparece", panel.queue_listen.isHidden())
w.cancel_batch_queue()
w.notify, w.player.pause = real_notify, real_pause
w.close()
wait(lambda: False, 0.3)
print("Fin de la prueba de escuchar en YouTube", flush=True)
os._exit(0)
