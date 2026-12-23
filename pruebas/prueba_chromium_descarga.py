"""Descarga de audio en segundo plano mediante Chromium (Playwright) como segunda opción a yt-dlp."""
import http.server
import json
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import _aislar  # noqa: F401  (datos aparte: nunca toca los tuyos)

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from PySide6.QtWidgets import QApplication, QLabel

app = QApplication([])
app.setStyle("Fusion")
from ui.fonts import load_app_fonts

load_app_fonts(app)

from config import load_settings, set_setting
from services import chromium_downloader as cd
from services import youtube_gate as gate
from services import youtube_service as ys
from services.ffmpeg_service import FFmpegService


def check(name, ok):
    print(("OK   " if ok else "FALLO"), name, flush=True)


def pump(secs):
    end = time.time() + secs
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)


TMP = Path(tempfile.mkdtemp(prefix="chr_dl_"))
FFMPEG = FFmpegService.get_ffmpeg_path()
check("FFmpeg disponible para convertir audio", bool(FFMPEG))

# Generamos un archivo WebM/Opus real de 5 segundos usando FFmpeg
WEBM_SRC = TMP / "sample_5s.webm"
subprocess.run(
    [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
     "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
     "-c:a", "libopus", "-b:a", "128k", str(WEBM_SRC)],
    check=True,
    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
)
AUDIO_BYTES = WEBM_SRC.read_bytes()
check("audio WebM real generado para el servidor de prueba", len(AUDIO_BYTES) > 10_000)


class _MockYouTubeHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        return

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if parsed.path == "/watch":
            vid = (qs.get("v") or ["test123"])[0]
            if vid == "drm999":
                pr = {
                    "playabilityStatus": {"status": "OK"},
                    "videoDetails": {"videoId": vid, "lengthSeconds": "5"},
                    "streamingData": {
                        "adaptiveFormats": [{
                            "itag": 251,
                            "mimeType": 'audio/webm; codecs="opus"',
                            "drmFamilies": ["widevine"],
                            "contentLength": str(len(AUDIO_BYTES)),
                        }]
                    },
                }
                body = f"<html><body><script>window.ytInitialPlayerResponse = {json.dumps(pr)};</script></body></html>"
            elif vid == "login999":
                pr = {
                    "playabilityStatus": {
                        "status": "LOGIN_REQUIRED",
                        "reason": "Inicia sesión para confirmar que no eres un bot",
                    },
                    "videoDetails": {"videoId": vid, "lengthSeconds": "5"},
                }
                body = f"<html><body><script>window.ytInitialPlayerResponse = {json.dumps(pr)};</script></body></html>"
            else:
                pr = {
                    "playabilityStatus": {"status": "OK"},
                    "videoDetails": {"videoId": vid, "lengthSeconds": "5"},
                    "streamingData": {"adaptiveFormats": []},
                }
                stream_url = (
                    f"/videoplayback?mime=audio%2Fwebm&itag=251&clen={len(AUDIO_BYTES)}"
                    f"&dur=5.0&ump=1&srfvp=1&range=0-16383"
                )
                body = (
                    "<html><body>"
                    "<div id='movie_player'></div>"
                    f"<audio id='aud' muted autoplay src='{stream_url}'></audio>"
                    "<script>"
                    f"window.ytInitialPlayerResponse = {json.dumps(pr)};"
                    f"document.querySelector('#movie_player').getVideoData = () => ({{video_id: '{vid}'}});"
                    "</script></body></html>"
                )
            data = body.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if parsed.path == "/videoplayback":
            # Si viene con ump=1 (petición inicial del <audio>), respondemos un trozo simulado;
            # cuando Chromium downloader quita ump=1 y pide rangos, devolvemos el WebM real por rangos.
            if "ump" in qs:
                chunk = AUDIO_BYTES[:4096]
                self.send_response(200)
                self.send_header("Content-Type", "audio/webm")
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                self.wfile.write(chunk)
                return
            rng = (qs.get("range") or [""])[0]
            if "-" in rng:
                s_str, e_str = rng.split("-", 1)
                start, end = int(s_str), min(int(e_str), len(AUDIO_BYTES) - 1)
                chunk = AUDIO_BYTES[start:end + 1]
                self.send_response(206)
                self.send_header("Content-Type", "audio/webm")
                self.send_header("Content-Length", str(len(chunk)))
                self.end_headers()
                self.wfile.write(chunk)
                return
            self.send_response(200)
            self.send_header("Content-Type", "audio/webm")
            self.send_header("Content-Length", str(len(AUDIO_BYTES)))
            self.end_headers()
            self.wfile.write(AUDIO_BYTES)
            return

        self.send_response(404)
        self.end_headers()


class _Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


server = _Server(("127.0.0.1", 0), _MockYouTubeHandler)
port = server.server_address[1]
srv_thread = threading.Thread(target=server.serve_forever, daemon=True)
srv_thread.start()
BASE = f"http://127.0.0.1:{port}"

try:
    # ------------------------------------------------------------ 1. Descarga directa real con Chromium headless
    progress_events = []
    out_mp3 = TMP / "directo.mp3"
    res_mp3 = cd.download_audio(
        url=f"{BASE}/watch?v=test123",
        output_file=out_mp3,
        format_code="320",
        ffmpeg_path=FFMPEG,
        expected_duration=5.0,
        on_progress=progress_events.append,
    )
    ok_dur, reason_dur = ys.verify_download(str(res_mp3), 5.0)
    check("Chromium headless descarga el flujo de audio y FFmpeg lo convierte a MP3",
          res_mp3.is_file() and res_mp3.stat().st_size > 20_000 and ok_dur)
    check("informa del progreso de descarga y conversión",
          any(e.get("status") == "downloading" for e in progress_events)
          and any(e.get("status") == "finished" for e in progress_events))

    out_m4a = TMP / "directo.m4a"
    res_m4a = cd.download_audio(url=f"{BASE}/watch?v=test123", output_file=out_m4a, format_code="m4a", ffmpeg_path=FFMPEG)
    check("también convierte a M4A correctamente", res_m4a.is_file() and res_m4a.stat().st_size > 10_000)

    # ------------------------------------------------------------ 2. Rechazo limpio de DRM y LOGIN_REQUIRED
    try:
        cd.download_audio(url=f"{BASE}/watch?v=drm999", output_file=TMP / "drm.mp3", ffmpeg_path=FFMPEG)
        drm_rejected = False
    except Exception as e:
        drm_rejected = "drm" in str(e).lower()
    check("rechaza contenido DRM limpiamente", drm_rejected)

    try:
        cd.download_audio(url=f"{BASE}/watch?v=login999", output_file=TMP / "login.mp3", ffmpeg_path=FFMPEG)
        login_detected = False
    except Exception as e:
        login_detected = "not a bot" in str(e).lower() or "login_required" in str(e).lower()
    check("detecta LOGIN_REQUIRED rápidamente sin quedarse colgado", login_detected)

    # ------------------------------------------------------------ 3. DownloadWorker: segunda opción automática tras fallo de yt-dlp
    yt_calls = []

    class _FakeBlockedYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=True):
            yt_calls.append(url)
            raise RuntimeError("Sign in to confirm you're not a bot")

    class _FakeYT:
        YoutubeDL = _FakeBlockedYDL

    orig_yt = ys._yt
    orig_lyrics = ys.DownloadWorker._embed_lyrics
    ys._yt = lambda: _FakeYT
    ys.DownloadWorker._embed_lyrics = staticmethod(lambda *a, **k: None)

    def run_worker(engine_mode: str, song_title: str) -> dict:
        set_setting(cd.DOWNLOAD_ENGINE_SETTING, engine_mode)
        gate.allow_trial()
        gate.note_ok()
        yt_calls.clear()
        out_dir = TMP / f"worker_{engine_mode}"
        out_dir.mkdir(exist_ok=True)
        item = {
            "id": f"id_{engine_mode}",
            "url": f"{BASE}/watch?v=test123",
            "title": song_title,
            "uploader": "Artista Prueba",
            "duration_secs": 5,
            "thumbnail": "",
        }
        worker = ys.DownloadWorker(item, str(out_dir), quality="192", organize="flat")
        results = []
        worker.finished_signal.connect(results.append)
        worker.run()
        return results[0] if results else {}

    try:
        # A: modo auto (por defecto) -> yt-dlp falla por bloqueo -> Chromium en segundo plano lo descarga
        r_auto = run_worker("auto", "Tema Auto")
        check("en modo auto, si yt-dlp sufre bloqueo pasa a Chromium en segundo plano y descarga",
              r_auto.get("success") is True
              and len(yt_calls) == 1
              and bool(r_auto.get("mp3_path")) and Path(r_auto["mp3_path"]).is_file()
              and not gate.blocked())

        # B: modo siempre Chromium -> no llama a yt-dlp y descarga por Chromium
        r_chr = run_worker("chromium", "Tema Chromium")
        check("en modo chromium descarga directamente con Chromium sin llamar a yt-dlp",
              r_chr.get("success") is True
              and len(yt_calls) == 0
              and bool(r_chr.get("mp3_path")) and Path(r_chr["mp3_path"]).is_file())

        # C: modo solo yt-dlp -> no usa Chromium y activa la pausa al sufrir bloqueo
        r_yt = run_worker("ytdlp", "Tema Solo YT")
        check("en modo solo yt-dlp no recurre a Chromium y respeta la pausa",
              r_yt.get("success") is False and len(yt_calls) == 1 and gate.blocked())
        gate.allow_trial()
        gate.note_ok()
    finally:
        ys._yt = orig_yt
        ys.DownloadWorker._embed_lyrics = orig_lyrics
        set_setting(cd.DOWNLOAD_ENGINE_SETTING, "auto")

    # ------------------------------------------------------------ 4. Ajustes → YouTube: selector de motor y encaje visual
    from ui.main_window import MainWindow

    w = MainWindow()
    w.audio_output.setVolume(0)
    w.resize(1360, 860)
    w.show()
    pump(0.6)
    sd = w.settings_dialog
    sd.open()
    sd.show_section("youtube")
    pump(0.2)

    check("Ajustes → YouTube ofrece «yt-dlp + Chromium si falla» por defecto",
          sd.yt_engine_combo.currentData() == "auto")
    gate.note_block()
    sd.yt_engine_combo.setCurrentIndex(sd.yt_engine_combo.findData("chromium"))
    pump(0.1)
    check("cambiar el motor a Chromium se guarda y permite reintentar",
          load_settings().get(cd.DOWNLOAD_ENGINE_SETTING) == "chromium" and not gate.blocked())
    sd.yt_engine_combo.setCurrentIndex(sd.yt_engine_combo.findData("auto"))
    pump(0.1)

    for size in ((1576, 854), (1000, 640)):
        w.resize(*size)
        pump(0.3)
        sd.show_section("youtube")
        pump(0.1)
        page = sd.pages.currentWidget()
        cut = [lbl.text() for lbl in page.findChildren(QLabel) if lbl.isVisible() and not lbl.wordWrap()
               and lbl.width() < lbl.sizeHint().width()]
        check(f"Ajustes → YouTube con selector de motor cabe a {size[0]}×{size[1]} ({cut})", not cut)

finally:
    server.shutdown()
    server.server_close()

print("FIN", flush=True)
os._exit(0)
