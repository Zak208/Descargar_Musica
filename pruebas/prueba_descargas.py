"""Pruebas de las descargas: elegir la versión correcta, comprobar el archivo, reintentos, carpetas, cola con pausa,
espacio en disco y actualización del motor de descargas.
Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_descargas.py"""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import _aislar  # noqa: F401  (datos temporales: no se tocan los del usuario)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

app = QApplication([])
from ui.fonts import load_app_fonts
load_app_fonts(app)         # los textos se miden con la letra real del programa
from services import storage_service, update_service, youtube_gate, youtube_service, ytdlp_loader
youtube_gate.GAP_S = youtube_gate.SLOW_GAP_S = 0.0        # aquí no se habla con YouTube (el ritmo se prueba en prueba_ritmo_youtube)
from services.ffmpeg_service import FFmpegService
from services.youtube_service import DownloadWorker, rank_candidates, verify_download


def check(label, cond):
    print(("OK   " if cond else "FALLO"), label, flush=True)


def pump(s=0.3):
    t = time.time()
    while time.time() - t < s:
        app.processEvents()
        time.sleep(0.02)


import mutagen
tmp = Path(tempfile.mkdtemp(prefix="desc_"))
good_src = str(tmp / "buena.mp3")           # audio propio: la prueba no depende de la música que haya en el equipo
subprocess.run([FFmpegService.get_ffmpeg_path(), "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=60",
                "-b:a", "128k", good_src], check=True)
good_len = int(mutagen.File(good_src).info.length)
clip = str(tmp / "clip.mp3")
subprocess.run([FFmpegService.get_ffmpeg_path(), "-y", "-v", "error", "-i", good_src, "-t", "12", "-c", "copy", clip], check=True)
clip_len = int(mutagen.File(clip).info.length)

# ---- elegir candidatos
entries = [{"id": "a", "duration": 400}, {"id": "b", "duration": 215}, {"id": "c", "duration": 205}, {"id": "d"}]
ranked = rank_candidates(entries, 210)
check("candidatos: primero los de duración parecida, en el orden de YouTube", ranked[0].endswith("=b") and ranked[1].endswith("=c"))
check("candidatos: los que no se parecen van detrás", ranked[-1].endswith("=a") or ranked[-1].endswith("=d"))

# ---- comprobar el archivo
check("comprobación: archivo correcto", verify_download(good_src, good_len)[0])
ok, why = verify_download(good_src, good_len + 120)
check("comprobación: duración muy distinta se rechaza", not ok and "esperaban" in why)
check("comprobación: sin duración esperada se acepta", verify_download(good_src, 0)[0])
empty = tmp / "vacio.mp3"
empty.write_bytes(b"x" * 100)
check("comprobación: archivo vacío se rechaza", not verify_download(str(empty), 0)[0])
check("comprobación: archivo inexistente se rechaza", not verify_download(str(tmp / "no.mp3"), 0)[0])


# ---- descarga completa con un yt-dlp simulado
class FakeYDL:
    plan = []            # [("ok", archivo) | ("error", texto)] por intento de descarga
    searched = []

    def __init__(self, opts):
        self.opts = opts

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def extract_info(self, url, download=True):
        if not download:
            FakeYDL.searched.append(url)
            return {"entries": [{"id": "malo", "duration": clip_len}, {"id": "bueno", "duration": good_len}]}
        kind, value = FakeYDL.plan.pop(0)
        FakeYDL.downloaded = getattr(FakeYDL, "downloaded", []) + [url]
        if kind == "error":
            raise RuntimeError(value)
        out = self.opts["outtmpl"].replace("%(ext)s", "mp3")
        shutil.copy(value, out)
        return {"id": "x", "ext": "mp3"}

    def prepare_filename(self, info):
        return self.opts["outtmpl"].replace("%(ext)s", "webm")


class FakeModule:
    YoutubeDL = FakeYDL


real_get = ytdlp_loader.get
ytdlp_loader.get = lambda: FakeModule
DownloadWorker._embed_lyrics = staticmethod(lambda *a: None)


def run_worker(item, **kw):
    results = []
    out = tmp / f"salida_{len(os.listdir(tmp))}"
    w = DownloadWorker(item, str(out), "320", **kw)
    w.finished_signal.connect(results.append)
    w.run()
    return results[0], out


item = {"id": "t1", "title": "Tema", "uploader": "Artista", "album": "Disco", "url": "ytsearch1:Artista Tema",
        "duration_secs": good_len, "thumbnail": ""}
FakeYDL.plan = [("ok", good_src)]
FakeYDL.searched = []
FakeYDL.downloaded = []
res, out = run_worker(item)
check("descarga: se comparan versiones y se baja la que dura lo esperado", res["success"] and FakeYDL.searched
      and FakeYDL.downloaded[0].endswith("bueno") and not res["warning"])
check("descarga: queda como «Artista - Tema.mp3» en la carpeta principal", (out / "Artista - Tema.mp3").is_file())

FakeYDL.plan = [("ok", clip), ("ok", good_src)]
FakeYDL.downloaded = []
bad_first = dict(item, id="t2", title="Tema 2")
orig_cands = DownloadWorker._candidates
DownloadWorker._candidates = lambda self, url, exp: ["https://y/malo", "https://y/bueno"]
res, out = run_worker(bad_first)
check("reintento: si la primera versión no dura lo esperado, prueba otra", res["success"] and not res["warning"]
      and FakeYDL.downloaded == ["https://y/malo", "https://y/bueno"] and verify_download(res["mp3_path"], good_len)[0])
check("reintento: no queda ningún archivo sobrante", [f.name for f in out.iterdir()] == ["Artista - Tema 2.mp3"])

FakeYDL.plan = [("ok", clip), ("ok", clip), ("ok", clip)]
FakeYDL.downloaded = []
DownloadWorker._candidates = lambda self, url, exp: ["https://y/1", "https://y/2", "https://y/3"]
res, out = run_worker(dict(item, id="t3", title="Tema 3"))
check("ninguna coincide: se queda la menos mala, con aviso", res["success"] and "esperaban" in res["warning"]
      and len(list(out.iterdir())) == 1)

FakeYDL.plan = [("error", "ERROR: Video unavailable"), ("ok", good_src)]
FakeYDL.downloaded = []
res, out = run_worker(dict(item, id="t4", title="Tema 4"))
check("reintento: si una versión no está disponible, prueba otra", res["success"] and len(FakeYDL.downloaded) == 2)

FakeYDL.plan = [("error", "getaddrinfo failed")]
FakeYDL.downloaded = []
res, out = run_worker(dict(item, id="t5", title="Tema 5"))
check("sin internet no se reintenta", not res["success"] and len(FakeYDL.downloaded) == 1)

BOT = "ERROR: [youtube] x: Sign in to confirm you’re not a bot. Use --cookies-from-browser or --cookies for the authentication."
FakeYDL.plan = [("error", BOT), ("ok", good_src)]
FakeYDL.downloaded = []
res, out = run_worker(dict(item, id="t6", title="Tema 6"))
check("bloqueo de YouTube: no se insiste con otra versión", not res["success"] and len(FakeYDL.downloaded) == 1)

check("bloqueo de YouTube: queda apuntado", youtube_gate.blocked())
FakeYDL.downloaded = []
res, out = run_worker(dict(item, id="t6b", title="Tema 6b"))
check("con la conexión frenada ya no se llama a YouTube", not res["success"] and not FakeYDL.downloaded)
youtube_gate.allow_trial()

RATE = ("ERROR: [youtube] x: Video unavailable. This content isn't available, try again later. The current session has been "
        "rate-limited by YouTube for up to an hour.")
FakeYDL.plan = [("error", RATE), ("ok", good_src)]
res, out = run_worker(dict(item, id="t6c", title="Tema 6c"))
check("límite por hora: tampoco se insiste con otra versión", not res["success"] and len(FakeYDL.downloaded) == 1)
youtube_gate.allow_trial()

DownloadWorker._candidates = orig_cands
real_extract = FakeYDL.extract_info


def blocked_extract(self, url, download=True):
    FakeYDL.downloaded.append(url)
    raise RuntimeError(BOT)


FakeYDL.extract_info = blocked_extract
FakeYDL.downloaded = []
res, out = run_worker(dict(item, id="t7", title="Tema 7"))
check("bloqueo de YouTube al buscar: una sola petición y se avisa", not res["success"] and "not a bot" in res["error"]
      and len(FakeYDL.downloaded) == 1)
FakeYDL.extract_info = real_extract
youtube_gate.allow_trial()

# ---- mensajes
from ui.friendly import friendly_error
check("mensaje: el bloqueo no culpa a la canción", "YouTube no deja descargar" in friendly_error(BOT))
check("mensaje: el límite por hora no dice que la canción no existe", "YouTube no deja descargar" in friendly_error(RATE))
check("mensaje: la restricción de edad se distingue", "restricción de edad" in friendly_error("Sign in to confirm your age"))
check("mensaje: formato no disponible", "no ofrece ahora el audio" in friendly_error("Requested format is not available."))
check("mensaje: rechazo 403", "ha rechazado" in friendly_error("unable to download video data: HTTP Error 403: Forbidden"))
check("mensaje: vídeo no disponible sigue igual", "no está disponible" in friendly_error("ERROR: Video unavailable"))

w_art = DownloadWorker(dict(item), str(tmp / "base"), "320", organize="artist")
w_alb = DownloadWorker(dict(item), str(tmp / "base"), "320", organize="artist_album")
w_flat = DownloadWorker(dict(item), str(tmp / "base"), "320", organize="flat")
check("carpetas: todas juntas por defecto", w_flat.target_dir("A", "B") == tmp / "base")
check("carpetas: por artista (el principal)", w_art.target_dir("Bizarrap & Quevedo", "X") == tmp / "base" / "Bizarrap")
check("carpetas: artista y álbum (sin álbum → «Sin álbum»)", w_alb.target_dir("Dib", "") == tmp / "base" / "Dib" / "Sin álbum")
ytdlp_loader.get = real_get

# ---- cola con pausa y espacio en disco
youtube_gate.note_ok()
from ui import downloads_mixin
from ui.main_window import MainWindow


class FakeWorker(QObject):
    finished_signal = Signal(dict)
    progress_signal = Signal(dict)
    started = []

    def __init__(self, item, *a, **k):
        super().__init__()
        self.item_info = item

    def start(self):
        FakeWorker.started.append(self.item_info["id"])

    def isRunning(self):
        return False


w = MainWindow()
w.audio_output.setVolume(0)
w.resize(1360, 860)
w.show()
pump(2.0)
downloads_mixin.DownloadWorker = FakeWorker
w.network.set_forced_offline(False)
storage_free = storage_service.free_disk_bytes
storage_service.free_disk_bytes = lambda p: 500 * 1024 ** 3
items = [dict(item, id=f"q{i}", title=f"Cola {i}", url=f"ytsearch1:q{i}") for i in range(6)]
w.start_batch_download(items)
expected_parallel = w.max_parallel_workers
check("cola: arrancan tantas como permite el equipo", len(FakeWorker.started) == expected_parallel and len(w.batch_queue) == 6 - expected_parallel)
w.pause_batch()
first = list(w._batch_workers)
first[0].finished_signal.emit({"success": True, "mp3_path": "x"})
pump(0.2)
check("pausa: al terminar una no arranca otra", len(FakeWorker.started) == expected_parallel and w.batch_paused)
w.resume_batch()
check("reanudar: vuelve a llenar los huecos", len(FakeWorker.started) > expected_parallel)
total_before = w.batch_total
w.start_batch_download([dict(w.batch_queue[0]), dict(item, id="extra", title="Extra", url="ytsearch1:e")])
check("cola: lo ya encolado no se repite y lo nuevo se suma", w.batch_total == total_before + 1 and "extra" in
      [i["id"] for i in w.batch_queue] + FakeWorker.started + [x.item_info["id"] for x in w._batch_workers])
w.cancel_batch_queue()
check("cancelar la cola vacía lo que esperaba", not w.batch_queue)
for wk in list(w._batch_workers):
    wk.finished_signal.emit({"success": True, "mp3_path": "x"})
pump(0.3)
check("al terminar todas la cola queda libre", not w._batch_workers and not w.batch_queue)

# YouTube frena la conexión → la cola se pausa sola, sin perder canciones
FakeWorker.started.clear()
said = []
real_notify, w.notify = w.notify, lambda m, *a, **k: said.append(m)
w.start_batch_download([dict(item, id=f"b{i}", title=f"Bloqueo {i}", url=f"ytsearch1:b{i}") for i in range(6)])
running = list(w._batch_workers)
n_started = len(FakeWorker.started)
said.clear()
for wk in running:
    wk.finished_signal.emit({"success": False, "error": BOT})
pump(0.2)
check("bloqueo: la cola se pausa y no arranca ninguna más", w.batch_paused and w.batch_blocked and len(FakeWorker.started) == n_started)
check("bloqueo: no se pierde ninguna canción", sorted(i["id"] for i in w.batch_queue) == [f"b{i}" for i in range(6)])
check("bloqueo: se avisa una sola vez", len(said) == 1 and "YouTube" in said[0])
check("bloqueo: no cuentan como fallidas", w.batch_failed_count == 0 and not any(
      e["info"]["id"].startswith("b") for _k, e in w.downloads.failed()))
w.downloads_panel.refresh_queue()
check("bloqueo: el panel dice por qué está en pausa", "por YouTube" in w.downloads_panel.queue_lbl.text())
from services import pending_downloads
check("bloqueo: la cola queda guardada aunque se cierre la aplicación", pending_downloads.count() == 6)
answers = []
w.quick_download(dict(item, id="suelta", title="Suelta", url="ytsearch1:suelta"), on_done=answers.append)
check("bloqueo: una canción suelta pasa a la cola sin llamar a YouTube", len(FakeWorker.started) == n_started
      and w.batch_queue[-1]["id"] == "suelta" and answers == [{"success": False, "queued": True}])
w._youtube_tick()
check("bloqueo: antes de tiempo no se reanuda", w.batch_blocked and len(FakeWorker.started) == n_started)
youtube_gate._state["until"] = time.time() - 1
w._youtube_tick()
check("bloqueo: pasada la espera se prueba sola, con una canción", not w.batch_blocked and len(FakeWorker.started) == n_started + 1)
w._batch_workers[0].finished_signal.emit({"success": False, "error": BOT})
check("bloqueo: si sigue frenada, espera más", w.batch_blocked and 3000 < youtube_gate.remaining() <= 3600)
w.batch_queue = [i for i in w.batch_queue if i["id"] != "suelta"]
w.batch_total = 6
pending_downloads.remove({"id": "suelta"})
n_started = len(FakeWorker.started)
w.resume_batch()
check("bloqueo: «Reanudar» sigue con la cola", len(FakeWorker.started) > n_started and not w.batch_blocked)
fail_first = True
while w._batch_workers:
    wk = w._batch_workers[0]
    wk.finished_signal.emit({"success": False, "error": "ERROR: Video unavailable"} if fail_first else {"success": True, "mp3_path": "x"})
    fail_first = False
pump(0.2)
check("al bajar una se olvida el bloqueo y no quedan pendientes suyas", not youtube_gate.on_trial() and pending_downloads.count() <= 1)
pending_downloads.clear()
check("resumen: no se anuncian como descargadas las que fallaron", "5 de 6" in w.batch_banner_label.text()
      and "Descarga completada" not in said)
w.start_batch_download([dict(item, id="solo", title="Solo", url="ytsearch1:solo")])
w._batch_workers[0].finished_signal.emit({"success": True, "mp3_path": "x"})
check("resumen: si todo va bien, sí se celebra", "¡Listo! 1 canción descargada" in w.batch_banner_label.text() and "Descarga completada" in said)
started = len(FakeWorker.started)
w.quick_download(dict(item, id="suelta2", title="Suelta 2", url="ytsearch1:s2"))
loose = next(e["worker"] for e in w.downloads.entries.values() if e["info"]["id"] == "suelta2")
loose.finished_signal.emit({"success": False, "error": BOT})
check("suelta frenada: pasa a la cola y no queda como fallida", [i["id"] for i in w.batch_queue] == ["suelta2"]
      and not any(e["info"]["id"] == "suelta2" for e in w.downloads.entries.values()))
youtube_gate._state.update(until=0.0, strikes=0)
w.cancel_batch_queue()
w.downloads.clear_finished()
w.show_downloads_panel()                # el panel ya está abierto cuando llega el bloqueo
pump(0.3)
panel = w.downloads_panel
w.quick_download(dict(item, id="suelta3", title="Suelta 3", url="ytsearch1:s3"))
pump(0.2)
low = panel.height()
next(e["worker"] for e in w.downloads.entries.values() if e["info"]["id"] == "suelta3").finished_signal.emit(
    {"success": False, "error": BOT})
pump(0.4)


def fits(p):
    shown = [b for b in (p.btn_clear, p.btn_retry, p.queue_toggle, p.queue_cancel, p.pending_now, p.pending_cancel) if b.isVisible()]
    return (all(b.width() >= b.sizeHint().width() for b in shown) and p.height() >= p.layout().totalHeightForWidth(p.width())
            and p.queue_lbl.height() >= p.queue_lbl.heightForWidth(p.queue_lbl.width()))


check("panel abierto: la canción frenada sale en la cola y no deja una fila muerta", not panel._rows and "Suelta 3" in panel.queue_lbl.text())
check("panel abierto: crece y no corta textos ni botones", panel.height() > low and panel.queue_toggle.isVisible() and fits(panel))
bad = FakeWorker(dict(item, id="mala"))
w.downloads.track(bad, bad.item_info)
bad.finished_signal.emit({"success": False, "error": "ERROR: Video unavailable"})
pump(0.4)
check("panel abierto: con una fallida además de la cola, tampoco se corta", panel.btn_retry.isVisible() and fits(panel))
panel.reject()

# un aviso largo en un resultado de la búsqueda no puede echar los botones fuera de la pantalla
from ui.song_card import SongResultCard
card = SongResultCard(dict(item, id="tarjeta", duration_str="3:00"), w)
before = card.minimumSizeHint().width()
card.status_detail_label.setVisible(True)
card.status_detail_label.setText(friendly_error(BOT) + " " + "texto muy largo " * 20)
check("búsqueda: un aviso largo no ensancha la fila", card.minimumSizeHint().width() == before)
card.worker = FakeWorker(card.item_info)
card.download_finished({"success": False, "error": BOT})
check("búsqueda: la canción frenada dice que está en cola", "En cola" in card.status_detail_label.text()
      and "tarjeta" in [i["id"] for i in w.batch_queue] and not w.btn_download_batch.isVisible())
card.deleteLater()
w.cancel_batch_queue()
check("cancelar la cola también borra lo guardado", pending_downloads.count() == 0 and not w.batch_blocked)
youtube_gate._state.update(until=0.0, strikes=0)
w.notify = real_notify

# poco espacio → pregunta antes de empezar
FakeWorker.started.clear()
storage_service.free_disk_bytes = lambda p: 100 * 1024 * 1024
asked = []
downloads_mixin.ask_confirm = lambda *a, **k: asked.append(a[2]) or False
w.start_batch_download([dict(item, id=f"s{i}", title=f"Poco {i}", url=f"ytsearch1:s{i}") for i in range(3)])
check("poco espacio: avisa y respeta el «no»", asked and "libres" in asked[0] and not FakeWorker.started)
downloads_mixin.ask_confirm = lambda *a, **k: True
w.start_batch_download([dict(item, id=f"s{i}", title=f"Poco {i}", url=f"ytsearch1:s{i}") for i in range(3)])
check("poco espacio: con «sí» descarga", len(FakeWorker.started) >= 1)
storage_service.free_disk_bytes = storage_free

# ---- actualización del motor de descargas
check("versiones se comparan bien", ytdlp_loader.parse_version("2026.08.19") > ytdlp_loader.parse_version("2026.03.31")
      and ytdlp_loader.parse_version("2026.10.01") > ytdlp_loader.parse_version("2026.09.30"))
from version import BUNDLED_YTDLP
import yt_dlp
check("la versión de yt-dlp incluida está anotada", BUNDLED_YTDLP == yt_dlp.version.__version__)
fake_zip = tmp / "yt_dlp_falso"
with zipfile.ZipFile(fake_zip, "w") as z:
    z.writestr("yt_dlp/version.py", "__version__ = '2099.01.01'\n")
real_updated = ytdlp_loader.UPDATED
ytdlp_loader.UPDATED = fake_zip
check("se lee la versión de dentro del archivo descargado", ytdlp_loader.updated_version() == "2099.01.01"
      and ytdlp_loader.active_version() in ("2099.01.01", yt_dlp.version.__version__))
ytdlp_loader.UPDATED = real_updated
try:
    tag = update_service.latest_ytdlp_tag()
    check(f"GitHub informa de la última versión de yt-dlp ({tag})", bool(tag) and ytdlp_loader.parse_version(tag) >= ytdlp_loader.parse_version(BUNDLED_YTDLP))
    results = []
    uw = update_service.YtdlpUpdateWorker(tag)
    uw.done.connect(lambda v: results.append(("ok", v)))
    uw.failed.connect(lambda m: results.append(("fallo", m)))
    uw.run()
    check("descarga del motor: se verifica la huella y se guarda", results and results[0] == ("ok", tag)
          and ytdlp_loader.updated_version() == tag)
    ytdlp_loader.remove_updated()
    app_new = update_service.latest_app_version()
    check(f"GitHub informa de la versión de la aplicación ({app_new})", app_new is not None)
except Exception as e:
    print("(sin internet: se omiten las pruebas de actualización)", type(e).__name__)
shutil.rmtree(tmp, ignore_errors=True)
print("FIN")
