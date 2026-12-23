"""Importar música propia: se copia sin tocar los originales, sin duplicar y en segundo plano, y se ofrece completar los datos.
No usa internet.  Se ejecuta desde la carpeta del proyecto:  python pruebas/prueba_importar.py"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import _aislar  # noqa: F401  (datos temporales: no se tocan los del usuario)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtWidgets import QApplication, QFileDialog, QLabel

app = QApplication([])
app.setStyle("Fusion")
from ui.fonts import load_app_fonts

load_app_fonts(app)
import config

config.update_settings(first_run_done=True, volume=0, discord_rpc=False, notify_track_change=False)
from services import import_service, tag_fixer
from services.ffmpeg_service import FFmpegService
from services.library_service import scan_files
from services.metadata_service import MetadataService


def check(label, cond):
    print(("OK   " if cond else "FALLO"), label, flush=True)


def wait(cond, seconds=8.0):
    end = time.time() + seconds
    while time.time() < end and not cond():
        app.processEvents()
        time.sleep(0.01)
    return cond()


tmp = Path(tempfile.mkdtemp(prefix="importar_"))
disc, music = tmp / "disco", tmp / "musica"
(disc / "cd1").mkdir(parents=True)
ffmpeg = FFmpegService.get_ffmpeg_path()


def song(path, seconds, freq=440):
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}", str(path)],
                   check=True)
    return str(path)


full = song(disc / "completa.mp3", 2)
MetadataService.embed_metadata(full, "Completa", "Ana", "Mi disco")
from mutagen.id3 import APIC, ID3

tags = ID3(full)
tags["APIC"] = APIC(encoding=3, mime="image/jpeg", type=3, desc="Cover", data=b"\xff\xd8\xff" + b"0" * 200)
tags.save(full)
bare = song(disc / "Nil Moliner - Esperando.mp3", 3)
track = song(disc / "cd1" / "Pista 1.m4a", 4)
wav = song(disc / "cd1" / "suelta.wav", 1)
(disc / "leeme.txt").write_text("no es música", encoding="utf-8")
os.utime(bare, (1_000_000_000, 1_000_000_000))
before = {p: (Path(p).read_bytes(), os.path.getmtime(p)) for p in (full, bare, track, wav)}

# ---- servicio
files = import_service.collect_audio([str(disc), full])
check("una carpeta se recorre entera, solo música y sin repetir", sorted(map(os.path.basename, files))
      == ["Nil Moliner - Esperando.mp3", "Pista 1.m4a", "completa.mp3", "suelta.wav"])
copied = import_service.copy_into(str(music), files)
check("se copian todas", len(copied) == 4 and all(os.path.isfile(c) for c in copied))
check("los originales quedan igual", all((Path(p).read_bytes(), os.path.getmtime(p)) == v for p, v in before.items()))
check("salen como añadidas hoy aunque el archivo sea antiguo", all(time.time() - os.path.getmtime(c) < 60 for c in copied))
check("importar otra vez no duplica", import_service.copy_into(str(music), files) == [])
mine = str(music / "Nil Moliner - Esperando.mp3")
MetadataService.embed_metadata(mine, "Esperando", "Nil Moliner", "Hijos de la Tierra")
check("ni siquiera después de completar sus datos", import_service.copy_into(str(music), [bare]) == [])
(tmp / "otro").mkdir()
same_name = song(tmp / "otro" / "completa.mp3", 5, 600)
again = import_service.copy_into(str(music), [same_name])
check("otra canción con el mismo nombre no pisa la que había", [os.path.basename(p) for p in again] == ["completa (2).mp3"])
check("lo que ya está en tu música no se copia", import_service.copy_into(str(music), [mine]) == [])
failed = []
real_copy = import_service.shutil.copyfile


def broken(src, dst):
    Path(dst).write_bytes(b"a medias")
    raise OSError("disco lleno")


import_service.shutil.copyfile = broken
new = song(tmp / "otro" / "nueva.mp3", 2, 700)
check("si falla la copia se dice y no queda nada a medias", import_service.copy_into(str(music), [new], failed=failed) == []
      and failed == [new] and not [n for n in os.listdir(music) if "nueva" in n])
import_service.shutil.copyfile = real_copy
stop = import_service.copy_into(str(tmp / "cancelada"), files, is_cancelled=lambda: True)
check("cancelar corta la copia", stop == [])
incomplete = import_service.incomplete_items(copied)
check("se detecta a cuáles les faltan datos (el WAV no los admite)",
      sorted(os.path.basename(i["local_path"]) for i in incomplete) == ["Nil Moliner - Esperando.mp3", "Pista 1.m4a"])

# ---- propuestas de datos (iTunes simulado)
RECORD = {"trackName": "Esperando", "artistName": "Nil Moliner", "collectionName": "Hijos de la Tierra", "artworkUrl100": "https://x/100x100bb.jpg"}
tag_fixer.search_itunes = lambda term, limit=6: [RECORD] if "Esperando" in term else [{"trackName": "Pista 1", "artistName": "Otro"}]
same = next(i for i in incomplete if "Nil" in i["local_path"])
check("si solo falta la portada también se propone", (tag_fixer.suggestion_for(same) or {}).get("proposed", {}).get("cover"))
check("y si no falta nada, no", tag_fixer.suggestion_for(dict(same, no_cover=False)) is None)

# ---- ventana
config.set_download_dir(str(tmp / "real"))
assert config.get_download_dir() == (tmp / "real").resolve()
from ui import library_tools, main_window
from ui.main_window import MainWindow

asked, told, dialogs = [], [], []
main_window.ask_confirm = lambda _w, title, text, **_k: asked.append((title, text)) or answers.get(title, True)
answers = {"Completar los datos": False}
w = MainWindow()
w.resize(1180, 760)
w.show()
wait(lambda: False, 0.5)
w.is_offline = lambda: False
w.notify = lambda text, *a, **k: told.append(text)
w.open_library()
wait(lambda: False, 0.6)
shots = os.environ.get("CAPTURAS")
page = w.page_library
for width in (1180, 800):
    w.resize(width, 760)
    wait(lambda: False, 0.4)
    check(f"el botón «Importar» y el título se ven enteros ({width} px)", page.btn_import.isVisible()
          and page.btn_import.width() >= page.btn_import.sizeHint().width()
          and all(x.width() >= x.sizeHint().width() for x in page.findChildren(QLabel) if x.text() == "Tu biblioteca")
          and page.btn_new.mapTo(page, page.btn_new.rect().topRight()).x() <= page.width())
    if shots:
        w.grab().save(os.path.join(shots, f"importar_{width}.png"))
w.resize(1180, 760)
QFileDialog.getExistingDirectory = staticmethod(lambda *_a, **_k: str(disc))
w.pick_music(True)
check("la ventana no se queda esperando a la copia", w._import_worker is not None and told[-1].startswith("Importando 4"))
w.import_audio_files([full])
check("no se mezclan dos importaciones", "Ya se está" in told[-1])
wait(lambda: w._import_worker is None)
check("al acabar se avisa y se ofrece completar los datos", "4 canciones añadidas a tu música" in told and asked[-1][0] == "Completar los datos"
      and "2 canciones" in asked[-1][1])
check("están en la carpeta de música", len(scan_files(str(tmp / "real"))) == 4)
wait(lambda: len(w.library_items()) == 4)
check("y en la biblioteca", len(w.library_items()) == 4)
answers["Completar los datos"] = True
w._on_music_imported([], incomplete, [])
dialog = next((d for d in w.findChildren(library_tools.TagFixDialog)), None)
wait(lambda: dialog is not None and len(dialog.rows) == 2 and dialog.progress.isHidden())
marks = {s["proposed"]["title"]: chk.isChecked() for chk, s in dialog.rows} if dialog else {}
check("la propuesta segura viene marcada y la dudosa (sin artista) no", marks == {"Esperando": True, "Pista 1": False})
if shots:
    w.grab().save(os.path.join(shots, "importar_datos.png"))
if dialog:
    dialog._close()
w._on_music_imported([], [], [])
check("si ya estaban, se dice", told[-1] == "Esas canciones ya estaban en tu música.")
w._on_music_imported([], [], ["a", "b"])
check("si alguna falla, se dice", told[-1] == "2 no se pudieron copiar")
main_window.storage_service.free_disk_bytes = lambda _p: 1000
w.import_audio_files([same_name])
check("sin espacio no se empieza", "No hay espacio" in told[-1] and w._import_worker is None)
QFileDialog.getExistingDirectory = staticmethod(lambda *_a, **_k: str(tmp / "cancelada"))
w.pick_music(True)
check("una carpeta sin música se explica", "no hay canciones" in told[-1])
from ui import dragdrop

mime = QMimeData()
mime.setUrls([QUrl.fromLocalFile(str(disc))])
got = []
w.import_audio_files = got.extend
check("arrastrar una carpeta sigue funcionando", dragdrop.handle_window_drop(w, mime) and len(got) == 4)
w.close()
wait(lambda: False, 0.3)
print("Fin de la prueba de importar", flush=True)
os._exit(0)
