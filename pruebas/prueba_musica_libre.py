"""Música libre (Internet Archive): licencias, títulos, orden, descarga sin pasar por YouTube y pestaña de la búsqueda.
No usa internet: el archivo se sirve desde este equipo.
Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_musica_libre.py"""
import http.server
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import _aislar  # noqa: F401  (datos temporales: no se tocan los del usuario)

from PySide6.QtWidgets import QApplication

app = QApplication([])
app.setStyle("Fusion")
from ui.fonts import load_app_fonts
load_app_fonts(app)
import config
from services import free_music, pending_downloads, youtube_gate, youtube_service
from services.ffmpeg_service import FFmpegService
from ui.friendly import friendly_error


def check(label, cond):
    print(("OK   " if cond else "FALLO"), label, flush=True)


def wait(cond, s=20.0):
    end = time.time() + s
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.02)
    return cond()


# ---- licencias, consulta y títulos
check("licencia CC con versión", free_music.license_name("http://creativecommons.org/licenses/by-nc-nd/3.0/es/") == "CC BY-NC-ND 3.0")
check("CC0 y dominio público", free_music.license_name("https://creativecommons.org/publicdomain/zero/1.0/") == "CC0"
      and free_music.license_name("http://creativecommons.org/publicdomain/mark/1.0/") == "Dominio público")
check("otra licencia o ninguna: no vale", not free_music.license_name("https://example.com/licencia") and not free_music.license_name(None))
q = free_music.build_query('Nil" OR mediatype:(movies) \\')
check("lo escrito no se interpreta como órdenes", 'mediatype:(movies)' not in q and q.count("(title:") == 4)
check("búsqueda sin letras: vacía", free_music.build_query("¡¿?!") == "")
check("un estilo se busca por sus etiquetas, con o sin tilde",
      "electronic" in free_music.build_query("electronica") and free_music.build_query("Electrónica") == free_music.build_query("electronica"))
check("título que es el nombre del archivo", free_music.clean_title("Aydio_-_02_-_Deltitnu", "Aydio", "x.mp3") == "Deltitnu")
check("título correcto: no se toca", free_music.clean_title("Prior To (alt. ver.)", "Full-Source", "x.mp3") == "Prior To (alt. ver.)"
      and free_music.clean_title("1999", "Uno", "x.mp3") == "1999")
check("sin título: sale del archivo", free_music.clean_title("", "Uno", "03 - Hola.mp3") == "Hola")


# ---- ficha de una publicación
def item(lic="http://creativecommons.org/licenses/by/3.0/", **meta):
    return {"metadata": {"identifier": "disco1", "title": "Mi disco", "creator": ["Ana"], "licenseurl": lic, **meta}, "files": [
        {"name": "01 uno.flac", "source": "original", "format": "Flac", "title": "Uno", "length": "200", "size": "900"},
        {"name": "01 uno.mp3", "source": "derivative", "original": "01 uno.flac", "format": "VBR MP3", "size": "500"},
        {"name": "01 uno_64kb.mp3", "source": "derivative", "original": "01 uno.flac", "format": "64Kbps MP3", "size": "100"},
        {"name": "sesion.mp3", "source": "original", "format": "VBR MP3", "length": "01:10:00", "size": "9000"},
        {"name": "dos.mp3", "source": "original", "format": "VBR MP3", "length": "03:20", "title": "Dos", "artist": "Leo", "size": "700"},
        {"name": "privada.mp3", "source": "original", "format": "VBR MP3", "length": "200", "private": "true", "size": "700"}]}


tracks = free_music.parse_item(item())
check("una canción por tema, sin sesiones largas ni privadas", [t["title"] for t in tracks] == ["Uno", "Dos"])
check("se elige el mejor MP3 y la dirección va codificada", tracks[0]["url"] == "https://archive.org/download/disco1/01%20uno.mp3")
check("artista de la canción o, si falta, del disco", [t["uploader"] for t in tracks] == ["Ana", "Leo"])
check("duración en segundos y en minutos", [t["duration_secs"] for t in tracks] == [200, 200])
check("sin licencia libre no se muestra", free_music.parse_item(item(lic="")) == [])
check("de acceso restringido no se muestra", free_music.parse_item(item(**{"access-restricted-item": "true"})) == [])
a = [{"title": f"a{i}", "uploader": "x"} for i in range(9)]
b = [{"title": "b0 rock", "uploader": "y"}]
check("por estilo se alternan los discos", [t["title"] for t in free_music.order_tracks([a, b], "rock")][:3] == ["a0", "b0 rock", "a1"])
check("por nombre, primero lo que coincide", free_music.order_tracks([a, b], "b0")[0]["title"] == "b0 rock")
check("se reconoce por su dirección", free_music.is_free(tracks[0]) and not free_music.is_free({"url": "ytsearch1:Ana Uno"})
      and not free_music.is_free({}))

# ---- descarga: servidor propio, con YouTube bloqueado y prohibido
tmp = Path(tempfile.mkdtemp(prefix="libre_"))
song = tmp / "tema.mp3"
subprocess.run([FFmpegService.get_ffmpeg_path(), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=40",
                "-b:a", "128k", str(song)], check=True)
status = {"code": 200}


class Handler(http.server.BaseHTTPRequestHandler):
    def do_HEAD(self):
        self.do_GET(False)

    def do_GET(self, body=True):
        data = song.read_bytes() if self.path.endswith(".mp3") and status["code"] == 200 else b"no"
        self.send_response(status["code"] if self.path.endswith(".mp3") else 404)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if body:
            self.wfile.write(data)

    def log_message(self, *_a):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
free_music.FILES = f"http://127.0.0.1:{server.server_address[1]}/download/"


def forbidden(*_a, **_k):
    raise AssertionError("la música libre no debe usar el acceso a YouTube")


real_access = youtube_service.yt_access_options
youtube_service.yt_access_options = forbidden
youtube_service.DownloadWorker._embed_lyrics = staticmethod(lambda *_a: None)       # las letras se buscan en internet


def track(n):
    return {"id": f"ia:disco1/{n}.mp3", "title": f"Tema {n}", "uploader": "Ana", "album": "Mi disco", "license": "CC BY 3.0",
            "url": f"{free_music.FILES}disco1/{n}.mp3", "thumbnail": "", "duration_secs": 40, "duration_str": "0:40"}


def download(info, quality="320"):
    got = []
    worker = youtube_service.DownloadWorker(info, str(tmp / "salida"), quality)
    worker.finished_signal.connect(got.append)
    worker.start()
    wait(lambda: got)
    worker.wait(5000)
    return got[0] if got else {}


youtube_gate.note_block()
until = youtube_gate._load()["until"]
import mutagen
import mutagen.id3
res = download(track("uno"))
check("se descarga aunque YouTube esté en pausa", res.get("success") and Path(res["mp3_path"]).name == "Ana - Tema uno.mp3")
if res.get("success"):
    tags = mutagen.id3.ID3(res["mp3_path"])
    note = str(tags.getall("COMM")[0]) if tags.getall("COMM") else ""
    check("lleva título, artista y disco", (str(tags["TIT2"]), str(tags["TPE1"]), str(tags["TALB"])) == ("Tema uno", "Ana", "Mi disco"))
    check("guarda autor, licencia y página", "Ana" in note and "CC BY 3.0" in note and "archive.org/details/disco1" in note)
    check("el MP3 no se vuelve a comprimir", abs(mutagen.File(res["mp3_path"]).info.bitrate - 128000) < 9000)
res = download(track("dos"), "flac")
check("también en otro formato, con su licencia", res.get("success") and "CC BY 3.0" in mutagen.File(res["mp3_path"])["comment"][0])
check("la pausa de YouTube no cambia", youtube_gate.blocked() and youtube_gate._load() == {"until": until, "strikes": 1})
status["code"] = 429
res = download(track("tres"))
check("servidor saturado: no se culpa a YouTube", not res.get("success") and "música libre" in friendly_error(res.get("error"))
      and youtube_gate._load()["strikes"] == 1)
status["code"] = 200

# ---- escucha previa
heard = []
pre = youtube_service.PreviewAudioWorker(url=track("uno")["url"])
pre.ready.connect(heard.append)
pre.start()
wait(lambda: heard, 5)
pre.wait(3000)
check("se escucha directamente, sin YouTube", heard == [track("uno")["url"]])

# ---- ventana: cola mezclada y pestaña
youtube_service.yt_access_options = real_access
config.set_download_dir(str(tmp / "musica"))            # la crea: si no existe, la aplicación usaría la carpeta real
assert config.get_download_dir() == (tmp / "musica").resolve()
from ui import search_mixin
from ui.main_window import MainWindow
from ui.song_card import SongResultCard

asked = []


class FakeCatalog(search_mixin.CatalogSearchWorker):
    def run(self):
        asked.append(("catálogo", self.query))
        self.results_ready.emit({"artists": [], "albums": [], "tracks": [
            {"id": "1", "title": "Esperando", "uploader": "Nil", "url": "ytsearch1:Nil Esperando", "duration_secs": 170, "duration_str": "2:50"}]})


answers = {"nil moliner": [], "Jazz": [track("uno"), track("dos")]}


def fake_search(query, is_cancelled=lambda: False):
    asked.append(("libre", query))
    if query == "caído":
        raise RuntimeError(free_music.BUSY)
    return answers.get(query, [])


search_mixin.CatalogSearchWorker = FakeCatalog
free_music.search = fake_search
w = MainWindow()
w.resize(1180, 760)
w.show()
wait(lambda: False, 0.5)
w.is_offline = lambda: False
w.confirm_download_size = lambda _i: True
yt_song = {"id": "yt1", "title": "De YouTube", "uploader": "Nil", "url": "ytsearch1:Nil De YouTube", "duration_secs": 170}
w.start_batch_download([yt_song, track("cuatro")])
wait(lambda: not w._batch_workers and w.batch_completed_count == 1)
check("cola mezclada: la libre baja y la de YouTube espera", [i["id"] for i in w.batch_queue] == ["yt1"] and w.batch_blocked
      and w.batch_failed_count == 0 and "En pausa" in w.batch_banner_label.text())
check("solo queda pendiente la de YouTube", [i["id"] for i in pending_downloads.load()] == ["yt1"])
check("bajar música libre no levanta la pausa", youtube_gate.blocked())
done = []
w.quick_download(track("cinco"), on_done=done.append)
wait(lambda: done)
check("una canción libre suelta tampoco espera", done and done[0].get("success"))
w.pause_batch()
w.batch_blocked = False
w.batch_queue.append(track("seis"))
w._fill_batch_workers()
check("si la pausa la pone el usuario, espera todo", not w._batch_workers and len(w.batch_queue) == 2)
w.cancel_batch_queue()


def cards():
    return [c.item_info["title"] for c in w.results_container.findChildren(SongResultCard)]


w.perform_search("nil moliner")
wait(lambda: cards() == ["Esperando"], 5)
check("con YouTube en pausa se sugiere la música libre", "Música libre" in w.status_label.text())
w.set_search_filter("free")
wait(lambda: "No hay música libre" in w.status_label.text(), 5)
check("sin resultados se explica y se ofrecen estilos", "estilo" in w.status_label.text() and cards() == [])
w.show_free_music("Jazz")
wait(lambda: len(cards()) == 2, 5)
check("al elegir un estilo salen sus canciones", cards() == ["Tema uno", "Tema dos"])
wait(lambda: False, 0.5)
card = w.results_container.findChildren(SongResultCard)[0]
check("la fila enseña el disco y la licencia", card.artist_label.full_text() == "Ana · Mi disco · CC BY 3.0"
      if hasattr(card.artist_label, "full_text") else "CC BY 3.0" in str(vars(card.artist_label)))
for width in (1180, 800):
    w.resize(width, 760)
    wait(lambda: False, 0.4)
    view = w.scroll_area.viewport()
    right = max(c.mapTo(view, c.rect().topRight()).x() for c in w.results_container.findChildren(SongResultCard))
    check(f"nada se sale por la derecha ({w.width()} px)", w.results_container.width() <= view.width() and right <= view.width())
    if os.environ.get("CAPTURAS"):
        w.grab().save(os.path.join(os.environ["CAPTURAS"], f"libre_{width}.png"))
w.set_search_filter("tracks")
wait(lambda: cards() == ["Esperando"], 5)
check("al volver a «Canciones» está lo de antes", cards() == ["Esperando"])
w.set_search_filter("free")
wait(lambda: asked[-1] == ("libre", "nil moliner"), 5)
w.perform_search("caído")
wait(lambda: "no responde" in w.status_label.text(), 5)
check("servidor caído: aviso claro", "música libre no responde" in w.status_label.text() and asked[-1] == ("libre", "caído"))
w.set_search_filter("all")
wait(lambda: cards() == ["Esperando"], 5)
check("al salir de la pestaña se hace la búsqueda normal que faltaba", asked[-1] == ("catálogo", "caído") and cards() == ["Esperando"])
server.shutdown()
w.close()
wait(lambda: False, 0.3)
print("Fin de la prueba de música libre", flush=True)
os._exit(0)
