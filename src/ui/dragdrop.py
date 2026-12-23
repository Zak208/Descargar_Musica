"""Arrastrar y soltar: canciones sobre una lista de la barra lateral, y enlaces o archivos de audio sobre la ventana."""
import json

from PySide6.QtCore import Qt, QMimeData, QByteArray, QPoint
from PySide6.QtGui import QDrag, QPixmap

from services.import_service import collect_audio
from services.spotify_service import is_spotify_url
from services.youtube_service import is_youtube_url

TRACK_MIME = "application/x-descargador-track"


def _clean(info: dict) -> dict:
    return {k: v for k, v in info.items() if isinstance(v, (str, int, float, bool, type(None)))}


def start_track_drag(widget, infos, source=None) -> None:
    """Empieza a arrastrar una o varias canciones (la fila se ve semitransparente bajo el ratón).
    `source` = (tipo, id) de la lista de la que salen, para poder reordenar dentro de una playlist."""
    infos = [infos] if isinstance(infos, dict) else list(infos)
    mime = QMimeData()
    payload = {"tracks": [_clean(i) for i in infos], "source": list(source) if source else None}
    mime.setData(TRACK_MIME, QByteArray(json.dumps(payload).encode("utf-8")))
    drag = QDrag(widget)
    drag.setMimeData(mime)
    pix = widget.grab()
    if pix.width() > 360:
        pix = pix.scaledToWidth(360, Qt.SmoothTransformation)
    ghost = QPixmap(pix.size())
    ghost.fill(Qt.transparent)
    from PySide6.QtGui import QPainter
    p = QPainter(ghost)
    p.setOpacity(0.7)
    p.drawPixmap(0, 0, pix)
    p.setOpacity(1.0)
    p.setRenderHint(QPainter.Antialiasing)
    from PySide6.QtGui import QColor, QPen
    from ui.styles import accent
    p.setPen(QPen(QColor(accent()), 2))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(1, 1, ghost.width() - 2, ghost.height() - 2, 8, 8)
    if len(infos) > 1:                      # insignia redonda con el número de canciones que se arrastran
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(accent()))
        p.drawEllipse(ghost.width() - 30, 6, 24, 24)
        p.setPen(QColor("#000000"))
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        p.drawText(ghost.width() - 30, 6, 24, 24, Qt.AlignCenter, str(min(len(infos), 99)))
    p.end()
    drag.setPixmap(ghost)
    drag.setHotSpot(QPoint(24, ghost.height() // 2))
    drag.exec(Qt.CopyAction)


def read_drop(mime) -> dict | None:
    """{'tracks': [...], 'source': [tipo, id] | None} de lo que se está arrastrando, o None."""
    if mime.hasFormat(TRACK_MIME):
        try:
            data = json.loads(bytes(mime.data(TRACK_MIME)).decode("utf-8"))
            return data if isinstance(data, dict) and data.get("tracks") else None
        except (ValueError, UnicodeDecodeError):
            return None
    return None


def read_dropped_tracks(mime) -> list:
    data = read_drop(mime)
    return data["tracks"] if data else []


def _dropped_links_and_files(mime) -> tuple:
    """(enlace de YouTube/Spotify o None, [archivos de audio])"""
    link = None
    paths = []
    for url in mime.urls() if mime.hasUrls() else []:
        if url.isLocalFile():
            paths.append(url.toLocalFile())
        else:
            text = url.toString()
            if is_youtube_url(text) or is_spotify_url(text):
                link = link or text
    if mime.hasText() and not link:
        text = mime.text().strip()
        if text and len(text) < 400 and (is_youtube_url(text) or is_spotify_url(text)):
            link = text
    return link, collect_audio(paths)


def can_accept_window_drop(mime) -> bool:
    if mime.hasFormat(TRACK_MIME):
        return False
    link, files = _dropped_links_and_files(mime)
    return bool(link or files)


def handle_window_drop(window, mime) -> bool:
    """Un enlace se busca/descarga; archivos de audio se ofrecen para añadirlos a tu música."""
    link, files = _dropped_links_and_files(mime)
    if link:
        window.topbar.set_text(link, silent=True)
        window.perform_search(link)
        return True
    if files:
        window.import_audio_files(files)
        return True
    return False
