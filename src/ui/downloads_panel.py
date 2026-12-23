"""Descargas en curso: seguimiento de todas las canciones que se están bajando y panel para verlas."""
from PySide6.QtCore import Qt, QObject, Signal, QTimer, QPoint
from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QWidget, QFrame, QMenu
)

from config import load_settings
from services import free_music, pending_downloads, youtube_gate
from ui.animations import flash
from ui.downloadfx import SmoothProgress, StepDots, step_for
from ui.friendly import friendly_error
from ui.styles import accent
from ui.textfx import RollLabel
from ui.overlay import InlineDialog
from ui.widgets import ElidedLabel

ACTIVE_STATES = ("active", "converting")
SMALL_BTN = "font-size: 12px; padding: 5px 12px; border-radius: 13px;"      # el botón normal no cabe en este panel


class DownloadsTracker(QObject):
    """Registra las descargas (de una canción o de una lista) y avisa cuando algo cambia.

    Los avisos se agrupan (4 por segundo como máximo) para no repintar la interfaz en cada porcentaje."""
    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries: dict = {}
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self.changed.emit)

    def _notify(self, immediate: bool = False):
        if immediate:
            self._timer.stop()
            self.changed.emit()
        elif not self._timer.isActive():
            self._timer.start()

    def track(self, worker, info: dict):
        key = id(worker)
        self.entries[key] = {
            "title": info.get("title", "Canción"),
            "artist": info.get("uploader", ""),
            "percent": 0,
            "state": "active",
            "error": "",
            "worker": worker,          # para poder cancelarla (mientras la fila exista, el id no se repite)
            "info": dict(info),
            "cancelled": False,
        }
        worker.progress_signal.connect(lambda d, k=key: self._progress(k, d))
        worker.finished_signal.connect(lambda r, k=key: self._finished(k, r))
        while len(self.entries) > 30:   # se conservan las últimas 30
            old = next((k for k, e in self.entries.items() if e["state"] not in ACTIVE_STATES), None)
            if old is None:
                break
            self.entries.pop(old)
        self._notify(immediate=True)

    def _progress(self, key, data: dict):
        entry = self.entries.get(key)
        if not entry:
            return
        entry["percent"] = int(data.get("percent", 0) or 0)
        entry["state"] = "converting" if data.get("status") == "converting" else "active"
        self._notify()

    def _finished(self, key, result: dict):
        entry = self.entries.get(key)
        if not entry:
            return
        ok = bool(result.get("success"))
        entry["state"] = "done" if ok else "error"
        entry["percent"] = 100 if ok else entry["percent"]
        entry["error"] = "" if ok else ("Descarga cancelada." if entry.get("cancelled") else friendly_error(result.get("error")))
        entry["worker"] = None             # ya terminó: no hace falta guardarla
        self._notify(immediate=True)

    def cancel(self, key):
        """Cancela una descarga en curso."""
        entry = self.entries.get(key)
        worker = entry.get("worker") if entry else None
        if worker is not None and entry["state"] in ACTIVE_STATES:
            entry["cancelled"] = True
            worker.cancel()

    def remove(self, key):
        """Quita la fila (por ejemplo, porque la canción ha vuelto a la cola)."""
        if self.entries.pop(key, None) is not None:
            self._notify(immediate=True)

    def failed(self) -> list:
        return [(k, e) for k, e in self.entries.items() if e["state"] == "error"]

    def active(self) -> list:
        return [e for e in self.entries.values() if e["state"] in ACTIVE_STATES]

    def overall_percent(self) -> int:
        act = self.active()
        return int(sum(e["percent"] for e in act) / len(act)) if act else 100

    def clear_finished(self):
        self.entries = {k: e for k, e in self.entries.items() if e["state"] in ACTIVE_STATES}
        self._notify(immediate=True)


class _Row(QFrame):
    """Fila de una descarga. Se reutiliza: solo se actualizan sus textos y su barra."""

    def __init__(self, key=None, on_action=None):
        super().__init__()
        self.key = key
        self.on_action = on_action
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.name = ElidedLabel("")
        self.name.setObjectName("SongTitle")
        self.name.setStyleSheet("font-size: 13px;")
        top.addWidget(self.name, stretch=1)
        self.action = QPushButton("")
        self.action.setCursor(Qt.PointingHandCursor)
        self.action.setStyleSheet("font-size: 11px; padding: 2px 10px;")
        self.action.clicked.connect(self._on_action)
        self.action.hide()
        top.addWidget(self.action)
        lay.addLayout(top)
        self.status = RollLabel("")
        self.status.setStyleSheet("font-size: 12px;")
        lay.addWidget(self.status)
        self.steps = StepDots()
        lay.addWidget(self.steps)
        self.bar = SmoothProgress()
        self.bar.setFixedHeight(5)
        lay.addWidget(self.bar)
        self._shown = None
        self._state = None

    def _on_action(self):
        if self.on_action is not None:
            self.on_action(self.action.property("kind"), self.key)

    def update_from(self, entry: dict):
        title = f"{entry['artist']} - {entry['title']}" if entry["artist"] else entry["title"]
        if self.name.fullText() != title:
            self.name.setText(title)
        state = entry["state"]
        green = accent()
        if state == "active":
            text, color = (f"Descargando… {entry['percent']}%" if entry["percent"] > 0 else "Buscando la canción…"), green
        elif state == "converting":
            text, color = "Preparando tu canción...", green
        elif state == "done":
            text, color = "Lista en tu música", green
        else:
            text, color = entry["error"] or "No se pudo descargar", "#FF6B6B"
        self.status.setWordWrap(state == "error")         # el motivo del fallo se lee entero (y no tapa «Reintentar»)
        self.status.setStyleSheet(f"font-size: 12px; color: {color}; background: transparent;")
        self.status.setText(text)
        self.steps.set_step(step_for(entry), failed=state == "error")
        if state == "done" and self._state not in (None, "done"):
            flash(self, accent(), 0.22, 700, 8)          # final feliz: un destello suave
        self._state = state
        busy = state in ACTIVE_STATES
        kind = "cancel" if busy else ("retry" if state == "error" else "")
        self.action.setProperty("kind", kind)
        self.action.setText("Cancelar" if kind == "cancel" else "Reintentar")
        self.action.setVisible(bool(kind))
        self.bar.setVisible(busy)
        if busy:
            if state == "converting":
                self.bar.setRange(0, 0)
            else:
                self.bar.setRange(0, 100)
                self.bar.setValue(entry["percent"])


class DownloadsPanel(InlineDialog):
    """Ventana flotante interna con las descargas en curso y las terminadas (no oscurece el resto)."""

    def __init__(self, tracker: DownloadsTracker, window, anchor_button: QWidget):
        super().__init__(window, auto_delete=False, modal=False,
                         anchor=lambda: anchor_button.mapTo(window, QPoint(anchor_button.width() - 400,
                                                                           anchor_button.height() + 8)))
        self.tracker = tracker
        self.window_ref = window
        self.setFixedWidth(400)
        self._rows: dict = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(10)

        title = QLabel("Descargas")
        title.setObjectName("SectionTitle")
        title.setStyleSheet("font-size: 18px;")
        root.addWidget(title)
        self.tools = QWidget()                  # en su propia fila: junto al título no caben los dos botones
        head = QHBoxLayout(self.tools)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(8)
        self.btn_clear = QPushButton("Limpiar terminadas")
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.clicked.connect(self.tracker.clear_finished)
        head.addWidget(self.btn_clear)
        self.btn_retry = QPushButton("Reintentar fallidas")
        self.btn_retry.setCursor(Qt.PointingHandCursor)
        self.btn_retry.clicked.connect(self._retry_failed)
        self.btn_retry.setVisible(False)
        head.addWidget(self.btn_retry)
        head.addStretch()
        root.addWidget(self.tools)

        # Cola de descargas (se pueden pausar y cancelar)
        self.queue_box = QFrame()
        self.queue_box.setObjectName("OfflineBanner")
        ql = QVBoxLayout(self.queue_box)        # el texto arriba y los botones debajo: así se lee entero
        ql.setContentsMargins(12, 10, 12, 10)
        ql.setSpacing(8)
        self.queue_lbl = QLabel("")
        self.queue_lbl.setWordWrap(True)
        self.queue_lbl.setStyleSheet("background: transparent; font-size: 12px; font-weight: 600;")
        ql.addWidget(self.queue_lbl)
        q_btns = QHBoxLayout()
        q_btns.setSpacing(8)
        ql.addLayout(q_btns)
        self.queue_toggle = QPushButton("Pausar")
        self.queue_toggle.setCursor(Qt.PointingHandCursor)
        self.queue_toggle.clicked.connect(self._queue_toggle)
        q_btns.addWidget(self.queue_toggle)
        self.queue_cancel = QPushButton("Cancelar")
        self.queue_cancel.setCursor(Qt.PointingHandCursor)
        self.queue_cancel.clicked.connect(lambda: self.window_ref.cancel_batch_queue())
        q_btns.addWidget(self.queue_cancel)
        self.queue_account = QPushButton("Usar cuenta")
        self.queue_account.setToolTip("Descargar con tu cuenta de YouTube")
        self.queue_account.setCursor(Qt.PointingHandCursor)
        self.queue_account.clicked.connect(self._open_account)
        self.queue_account.setVisible(False)
        q_btns.addWidget(self.queue_account)
        q_btns.addStretch()
        self.queue_listen = QPushButton("Escuchar en YouTube")
        self.queue_listen.setToolTip("Se abre en tu navegador, sin descargar nada")
        self.queue_listen.setCursor(Qt.PointingHandCursor)
        self.queue_listen.clicked.connect(self._queue_listen)
        self.queue_listen.setVisible(False)
        ql.addWidget(self.queue_listen, alignment=Qt.AlignLeft)
        root.addWidget(self.queue_box)
        self.queue_box.setVisible(False)

        # Pendientes (descargas que esperan a que vuelva internet)
        self.pending_box = QFrame()
        self.pending_box.setObjectName("OfflineBanner")
        pl = QVBoxLayout(self.pending_box)
        pl.setContentsMargins(12, 10, 12, 10)
        pl.setSpacing(8)
        self.pending_lbl = QLabel("")
        self.pending_lbl.setWordWrap(True)
        self.pending_lbl.setStyleSheet("background: transparent; font-size: 12px; font-weight: 600;")
        pl.addWidget(self.pending_lbl)
        p_btns = QHBoxLayout()
        p_btns.setSpacing(8)
        pl.addLayout(p_btns)
        self.pending_now = QPushButton("Descargar ahora")
        self.pending_now.setCursor(Qt.PointingHandCursor)
        self.pending_now.clicked.connect(self._pending_now)
        p_btns.addWidget(self.pending_now)
        self.pending_cancel = QPushButton("Cancelar")
        self.pending_cancel.setCursor(Qt.PointingHandCursor)
        self.pending_cancel.clicked.connect(self._pending_cancel)
        p_btns.addWidget(self.pending_cancel)
        p_btns.addStretch()
        root.addWidget(self.pending_box)
        for btn in (self.btn_clear, self.btn_retry, self.queue_toggle, self.queue_cancel, self.queue_account, self.queue_listen,
                    self.pending_now, self.pending_cancel):
            btn.setStyleSheet(SMALL_BTN)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 4, 0)
        self.body_layout.setSpacing(12)
        self.body_layout.setAlignment(Qt.AlignTop)
        self.scroll.setWidget(self.body)
        root.addWidget(self.scroll)

        self.empty = QLabel("No hay descargas en curso.\nCuando descargues una canción la verás aquí.")
        self.empty.setObjectName("SectionSubtitle")
        self.empty.setWordWrap(True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setStyleSheet("padding: 24px 0px;")
        self.body_layout.addWidget(self.empty)

        # Solo se actualiza mientras está visible
        self.tracker.changed.connect(self._on_changed)

    def _on_changed(self):
        if self.isVisible():
            self.refresh()

    def refresh_queue(self):
        w = self.window_ref
        n = len(w.batch_queue)
        show = n > 0 or (w.batch_paused and bool(w._batch_workers))
        self.queue_box.setVisible(show)
        if show:
            names = ", ".join(f"«{i.get('title', 'canción')}»" for i in w.batch_queue) if n <= 2 else f"{n} canciones"
            text = f"{names} en cola" if n else "Terminando las últimas"
            if w.batch_blocked:
                text += f" · en pausa por YouTube. No tienes que hacer nada: se prueba sola {youtube_gate.resume_when()}."
            elif w.batch_paused:
                text += " · en pausa"
            self.queue_lbl.setText(text)
            self.queue_account.setVisible(w.batch_blocked and not load_settings().get("cookies_browser"))
            self.queue_listen.setVisible(w.batch_blocked and bool(self._waiting_songs()))
            self.queue_toggle.setText("Probar ya" if w.batch_blocked else "Reanudar" if w.batch_paused else "Pausar")

    def _waiting_songs(self) -> list:
        return [i for i in self.window_ref.batch_queue if not free_music.is_free(i)]

    def _queue_listen(self):
        """Con una sola canción se abre directamente; con varias, se elige."""
        songs = self._waiting_songs()
        if len(songs) == 1:
            self.window_ref.listen_on_youtube(songs[0])
            return
        menu = QMenu(self)
        for info in songs[:20]:
            name = " - ".join(t for t in (info.get("uploader"), info.get("title")) if t)
            act = menu.addAction(name.replace("&", "&&"))
            act.triggered.connect(lambda _=False, i=info: self.window_ref.listen_on_youtube(i))
        menu.exec(self.queue_listen.mapToGlobal(self.queue_listen.rect().bottomLeft()))

    def _open_account(self):
        self.reject()
        self.window_ref.open_settings("youtube")

    def _queue_toggle(self):
        if self.window_ref.batch_paused:
            self.window_ref.resume_batch()
        else:
            self.window_ref.pause_batch()

    def refresh_pending(self):
        n = pending_downloads.count()
        if self.window_ref.batch_queue or self.window_ref._batch_workers:      # ya se ven en la cola de arriba
            n = 0
        self.pending_box.setVisible(n > 0)
        if n:
            offline = self.window_ref.is_offline()
            self.pending_lbl.setText(f"{n} {'canciones' if n != 1 else 'canción'} esperando: "
                                     + ("se descargarán cuando vuelva internet." if offline else "listas para descargarse."))
            self.pending_now.setVisible(not offline)

    def _pending_now(self):
        self.window_ref.resume_pending_downloads()

    def _pending_cancel(self):
        pending_downloads.clear()
        self.window_ref._reload_pending_keys()
        self.window_ref.refresh_download_marks()
        self.refresh_pending()

    def _row_action(self, kind: str, key):
        entry = self.tracker.entries.get(key)
        if kind == "cancel":
            self.tracker.cancel(key)
        elif kind == "retry" and entry:
            info = entry.get("info") or {}
            self.tracker.entries.pop(key, None)             # la fila vieja se sustituye por la del nuevo intento
            self.window_ref.quick_download(info)
            self.refresh()

    def _retry_failed(self):
        for key, entry in list(self.tracker.failed()):
            if not entry.get("cancelled"):
                self._row_action("retry", key)

    def refresh(self):
        entries = self.tracker.entries
        for key in [k for k in self._rows if k not in entries]:
            row = self._rows.pop(key)
            self.body_layout.removeWidget(row)
            row.setParent(None)
            row.deleteLater()
        for pos, (key, entry) in enumerate(reversed(list(entries.items()))):
            row = self._rows.get(key)
            if row is None:
                row = _Row(key, self._row_action)
                self._rows[key] = row
                self.body_layout.insertWidget(pos, row)
            else:
                current = self.body_layout.itemAt(pos).widget() if pos < self.body_layout.count() else None
                if current is not row:
                    self.body_layout.removeWidget(row)
                    self.body_layout.insertWidget(pos, row)
            row.update_from(entry)
        self.refresh_pending()
        self.refresh_queue()
        self.empty.setVisible(not entries and self.queue_box.isHidden() and self.pending_box.isHidden())
        self.scroll.setVisible(bool(entries) or not self.empty.isHidden())
        self.btn_clear.setVisible(any(e["state"] not in ACTIVE_STATES for e in entries.values()))
        self.btn_retry.setVisible(any(e["state"] == "error" and not e.get("cancelled") for e in entries.values()))
        self.tools.setVisible(not self.btn_clear.isHidden() or not self.btn_retry.isHidden())
        self.body_layout.activate()
        width = self.width() - 36 - 4           # los avisos largos ocupan varias líneas: se mide con el ancho real
        need = max(self.body.sizeHint().height(), self.body_layout.heightForWidth(width) if self.body_layout.hasHeightForWidth() else 0)
        self.scroll.setFixedHeight(max(70, min(380, need + 6)))
        self._fit()

    def _fit(self):
        """Ajusta el alto del panel a lo que contiene: si no, lo que aparece con el panel abierto quedaba cortado."""
        lay = self.layout()
        lay.activate()
        height = lay.totalHeightForWidth(self.width()) if lay.hasHeightForWidth() else lay.totalSizeHint().height()
        self.setFixedHeight(height)
        if self.isVisible():
            self._host._place(self)

    def toggle(self):
        if self.isVisible():
            self.reject()
        else:
            self.refresh()
            self.open()
