"""Ventana de Ajustes: calidad, destino de descargas, espacio, copia de seguridad, rendimiento y tema visual."""
from PySide6.QtCore import Qt, QSize, QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame, QGridLayout, QScrollArea, QStackedWidget, QWidget, QFileDialog
)

from config import (
    get_download_dir, get_audio_quality, get_organize_mode, load_settings, set_setting
)
from services import backup_service, chromium_downloader, chromium_session, m3u_service, quality, storage_service, youtube_account, youtube_gate
from ui.common import _ACTIVE_THREADS
from ui.dialogs import ask_confirm, show_message
from ui.styles import THEME_CONFIGS
from ui.icons import icon
from version import __version__
from ui.overlay import InlineDialog
from ui import motion, perf
from ui.controls import NoWheelComboBox, SegmentedControl, ToggleSwitch as QCheckBox
from ui.perf import eco, set_eco, visualizer_enabled, set_visualizer
from ui.playback_options import FADES


def _group(title: str, hint: str = "") -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("SettingsGroup")
    lay = QVBoxLayout(frame)
    lay.setContentsMargins(18, 14, 18, 16)
    lay.setSpacing(8)
    lbl = QLabel(title)
    lbl.setObjectName("SettingsLabel")
    lay.addWidget(lbl)
    if hint:
        h = QLabel(hint)
        h.setObjectName("SettingsHint")
        h.setWordWrap(True)
        lay.addWidget(h)
    return frame, lay


def _button(text: str, icon_name: str | None = None) -> QPushButton:
    b = QPushButton(" " + text if icon_name else text)
    b.setObjectName("SidebarSecondaryBtn")
    if icon_name:
        b.setIcon(icon(icon_name))
        b.setIconSize(QSize(16, 16))
    b.setCursor(Qt.PointingHandCursor)
    b.setMinimumHeight(36)
    return b


SECTIONS = (
    ("descargas", "Descargas", "download.svg"),
    ("youtube", "YouTube", "user.svg"),
    ("sonido", "Reproducción", "play.svg"),
    ("aspecto", "Apariencia", "palette.svg"),
    ("rendimiento", "Rendimiento", "sliders.svg"),
    ("conexion", "Conexión", "wifi.svg"),
    ("espacio", "Copias y espacio", "folder.svg"),
    ("actualizar", "Actualizaciones", "refresh.svg"),
)


def _hint(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("SettingsHint")
    lbl.setWordWrap(True)
    return lbl


def _row(title: str, control: QWidget, hint: str = "", width: int = 280) -> QWidget:
    """Una opción: a la izquierda qué es (y una frase corta si hace falta) y a la derecha el control."""
    box = QWidget()
    lay = QHBoxLayout(box)
    lay.setContentsMargins(0, 4, 0, 4)
    lay.setSpacing(20)
    text = QVBoxLayout()
    text.setSpacing(2)
    name = QLabel(title)
    name.setObjectName("SettingsName")
    name.setWordWrap(True)
    text.addWidget(name)
    if hint:
        text.addWidget(_hint(hint))
    lay.addLayout(text, stretch=1)
    if width:
        control.setFixedWidth(width)
    lay.addWidget(control, alignment=Qt.AlignVCenter)
    return box


def _toggle(switch: QCheckBox, hint: str = "") -> QWidget:
    box = QWidget()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(0, 2, 0, 4)
    lay.setSpacing(0)
    lay.addWidget(switch)
    if hint:
        h = _hint(hint)
        h.setContentsMargins(0, 0, 70, 0)           # no se mete debajo del interruptor
        lay.addWidget(h)
    return box


class SettingsDialog(InlineDialog):
    """Contenedor de los controles de ajustes, por secciones. La ventana principal conecta sus señales."""

    def __init__(self, current_theme: str, parent=None):
        super().__init__(parent, auto_delete=False)
        self.window_ref = parent
        self.setWindowTitle("Ajustes")
        self._asking_contrast = False
        self._account_worker = None
        self._chromium_worker = None

        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # --- menú de secciones
        self.nav = QFrame()
        self.nav.setObjectName("SettingsNav")
        nav_lay = QVBoxLayout(self.nav)
        nav_lay.setContentsMargins(14, 22, 14, 18)
        nav_lay.setSpacing(4)
        self.nav_title = QLabel("Ajustes")
        self.nav_title.setObjectName("SectionTitle")
        self.nav_title.setContentsMargins(8, 0, 0, 10)
        nav_lay.addWidget(self.nav_title)
        self.nav_buttons = []
        for i, (_key, name, icon_name) in enumerate(SECTIONS):
            b = QPushButton("  " + name)
            b.setObjectName("SettingsNavBtn")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setIcon(icon(icon_name))
            b.setIconSize(QSize(18, 18))
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(name)
            b.setAccessibleName(name)
            b.clicked.connect(lambda _=False, n=i: self.show_section(n))
            nav_lay.addWidget(b)
            self.nav_buttons.append(b)
        nav_lay.addStretch()
        self.version_lbl = _hint(f"Versión {__version__}")
        self.version_lbl.setContentsMargins(8, 0, 0, 0)
        nav_lay.addWidget(self.version_lbl)
        outer.addWidget(self.nav)

        # --- contenido
        right = QVBoxLayout()
        right.setContentsMargins(26, 20, 18, 18)
        right.setSpacing(12)
        head = QHBoxLayout()
        self.section_title = QLabel("")
        self.section_title.setObjectName("SectionTitle")
        head.addWidget(self.section_title, stretch=1)
        btn_x = QPushButton("")
        btn_x.setObjectName("IconBtn")
        btn_x.setIcon(icon("x.svg", "#B3B3B3"))
        btn_x.setIconSize(QSize(18, 18))
        btn_x.setToolTip("Cerrar (Esc)")
        btn_x.setAccessibleName("Cerrar ajustes")
        btn_x.setCursor(Qt.PointingHandCursor)
        btn_x.clicked.connect(self.accept)
        head.addWidget(btn_x)
        right.addLayout(head)
        self.pages = QStackedWidget()
        right.addWidget(self.pages, stretch=1)
        outer.addLayout(right, stretch=1)

        for build in (self._page_downloads, self._page_youtube, self._page_playback, lambda: self._page_look(current_theme),
                      self._page_performance, self._page_connection, self._page_space, self._page_updates):
            self._new_page()
            build()
            self._lay.addStretch(1)
        self.show_section(0)
        self.refresh_space()

    # ------------------------------------------------------------ secciones
    def _new_page(self):
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        body = QWidget()
        body.setObjectName("SettingsBody")
        self._lay = QVBoxLayout(body)
        self._lay.setContentsMargins(0, 0, 12, 0)
        self._lay.setSpacing(14)
        scroll.setWidget(body)
        self.pages.addWidget(scroll)

    def _card(self, title: str = "", hint: str = "") -> QVBoxLayout:
        frame = QFrame()
        frame.setObjectName("SettingsGroup")
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(20, 16, 20, 16)
        lay.setSpacing(8)
        if title:
            lbl = QLabel(title)
            lbl.setObjectName("SettingsLabel")
            lay.addWidget(lbl)
        if hint:
            lay.addWidget(_hint(hint))
        self._lay.addWidget(frame)
        return lay

    def show_section(self, which):
        """Muestra una sección, por su número o por su clave («youtube»)."""
        if isinstance(which, str):
            which = next((i for i, s in enumerate(SECTIONS) if s[0] == which), 0)
        self.nav_buttons[which].setChecked(True)
        self.section_title.setText(SECTIONS[which][1])
        self.pages.setCurrentIndex(which)

    def adjustSize(self):
        """Se adapta a la ventana (la capa llama aquí al abrir y al cambiar de tamaño): grande si hay sitio, y nunca se sale."""
        room = self._host.size()
        width, height = min(1000, room.width() - 48), min(700, room.height() - 48)
        compact = width < 760                       # en ventanas estrechas el menú se queda en iconos
        self.nav.setFixedWidth(72 if compact else 236)
        self.nav_title.setVisible(not compact)
        self.version_lbl.setVisible(not compact)
        for b, (_key, name, _icon) in zip(self.nav_buttons, SECTIONS):
            b.setText("" if compact else "  " + name)
        self.setFixedSize(max(420, width), max(320, height))

    # --- Descargas
    def _page_downloads(self):
        lay = self._card("Calidad de la música")
        row = QHBoxLayout()
        self.quality_combo = NoWheelComboBox()
        for key, *_rest in quality.QUALITIES:
            self.quality_combo.addItem(quality.label(key), key)
        idx = self.quality_combo.findData(get_audio_quality())
        if idx >= 0:
            self.quality_combo.setCurrentIndex(idx)
        self.quality_combo.setSizeAdjustPolicy(NoWheelComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.quality_combo.setMinimumContentsLength(12)     # su texto más largo no obliga a ensanchar la página
        row.addWidget(self.quality_combo, stretch=1)
        self.btn_format_info = _button("¿Cuál me conviene?", "info.svg")
        row.addWidget(self.btn_format_info)
        lay.addLayout(row)

        lay = self._card("Carpeta de tu música")
        row = QHBoxLayout()
        row.setSpacing(16)
        self.lbl_download_dir = _hint(str(get_download_dir()))
        self.lbl_download_dir.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(self.lbl_download_dir, stretch=1)
        self.btn_change_dir = _button("Cambiar carpeta...", "folder.svg")
        row.addWidget(self.btn_change_dir)
        lay.addLayout(row)
        self.organize_combo = NoWheelComboBox()
        for value, text in (("flat", "Todas juntas"), ("artist", "Una carpeta por artista"),
                            ("artist_album", "Artista y álbum")):
            self.organize_combo.addItem(text, value)
        self.organize_combo.setCurrentIndex(max(0, self.organize_combo.findData(get_organize_mode())))
        self.organize_combo.currentIndexChanged.connect(lambda _i: self._save_value("organize", self.organize_combo.currentData()))
        lay.addWidget(_row("Organizar las canciones", self.organize_combo, "Solo para las que descargues desde ahora."))

    # --- YouTube
    def _page_youtube(self):
        lay = self._card()
        top = QHBoxLayout()
        self.lbl_account = QLabel("")
        self.lbl_account.setObjectName("SettingsBig")
        top.addWidget(self.lbl_account, stretch=1)
        self.btn_disconnect = _button("Dejar de usar la cuenta")
        self.btn_disconnect.clicked.connect(self._disconnect_account)
        top.addWidget(self.btn_disconnect)
        lay.addLayout(top)
        self.lbl_account_hint = _hint("")
        lay.addWidget(self.lbl_account_hint)

        lay = self._card("Conectar tu cuenta", "Aquí no se escribe la contraseña: inicias sesión en Chromium integrado o en tu navegador y la aplicación usa esa sesión.")
        self.cookies_combo = NoWheelComboBox()
        saved = load_settings().get("cookies_browser", "")
        for key in youtube_account.BROWSERS:
            if key in (youtube_account.CHROMIUM_KEY, "firefox") or key == saved or youtube_account.installed(key):
                suffix = " (recomendado)" if key == youtube_account.CHROMIUM_KEY else ""
                self.cookies_combo.addItem(youtube_account.name_of(key) + suffix, key)
        first = saved if self.cookies_combo.findData(saved) >= 0 else youtube_account.CHROMIUM_KEY
        self.cookies_combo.setCurrentIndex(self.cookies_combo.findData(first))
        self.cookies_combo.currentIndexChanged.connect(lambda _i: self._refresh_account())
        lay.addWidget(_row("1. Elige el navegador", self.cookies_combo))
        self.btn_open_youtube = _button("Abrir Chromium")
        self.btn_open_youtube.clicked.connect(self._open_youtube)
        lay.addWidget(_row("2. Inicia sesión en YouTube", self.btn_open_youtube, "Con Chromium integrado la conexión se guarda sola al iniciar sesión."))
        self.btn_connect = _button("Conectar")
        self.btn_connect.setProperty("primary", True)
        self.btn_connect.clicked.connect(self._connect_account)
        lay.addWidget(_row("3. Vuelve aquí y conecta", self.btn_connect))
        self.lbl_account_result = QLabel("")
        self.lbl_account_result.setObjectName("SettingsResult")
        self.lbl_account_result.setWordWrap(True)
        self.lbl_account_result.setVisible(False)
        lay.addWidget(self.lbl_account_result)
        warn = QLabel("Usa mejor una cuenta secundaria: YouTube puede suspender las cuentas que descargan con programas.")
        warn.setObjectName("SettingsWarn")
        warn.setWordWrap(True)
        lay.addWidget(warn)

        lay = self._card()
        self.yt_engine_combo = NoWheelComboBox()
        self.yt_engine_combo.addItem("yt-dlp + Chromium si falla (recomendado)", "auto")
        self.yt_engine_combo.addItem("Siempre Chromium en segundo plano", "chromium")
        self.yt_engine_combo.addItem("Solo yt-dlp", "ytdlp")
        self.yt_engine_combo.setCurrentIndex(max(0, self.yt_engine_combo.findData(chromium_downloader.get_download_engine())))
        self.yt_engine_combo.currentIndexChanged.connect(self._on_yt_engine_changed)
        lay.addWidget(_row("Motor de descarga", self.yt_engine_combo,
                           "Si YouTube frena yt-dlp, Chromium intenta descargar la canción en segundo plano."))
        self.yt_client_combo = NoWheelComboBox()
        self.yt_client_combo.addItem("Normal (recomendado)", "android_web")
        self.yt_client_combo.addItem("Automático", "auto")
        self.yt_client_combo.setCurrentIndex(max(0, self.yt_client_combo.findData(load_settings().get("yt_client", "android_web"))))
        self.yt_client_combo.currentIndexChanged.connect(lambda _i: self._save_value("yt_client", self.yt_client_combo.currentData()))
        lay.addWidget(_row("Modo de acceso sin cuenta", self.yt_client_combo, "Cámbialo solo si las descargas fallan a menudo."))
        self._refresh_account()

    # --- Reproducción
    def _page_playback(self):
        lay = self._card("Sonido")
        self.chk_normalize = QCheckBox("Igualar el volumen entre canciones")
        self.chk_normalize.setChecked(bool(load_settings().get("normalize_volume", True)))
        self.chk_normalize.toggled.connect(lambda on: self.window_ref.set_normalize(on))
        lay.addWidget(_toggle(self.chk_normalize))
        self.fade_combo = NoWheelComboBox()
        for seconds, text in FADES:
            self.fade_combo.addItem(text, seconds)
        self.fade_combo.setCurrentIndex(max(0, self.fade_combo.findData(int(load_settings().get("fade_seconds", 0)))))
        self.fade_combo.currentIndexChanged.connect(lambda _i: self.window_ref.set_fade_seconds(self.fade_combo.currentData()))
        lay.addWidget(_row("Fundido entre canciones", self.fade_combo))
        self.chk_autoplay = QCheckBox("Seguir con canciones parecidas al terminar")
        self.chk_autoplay.setChecked(bool(load_settings().get("autoplay_enabled", True)))
        self.chk_autoplay.toggled.connect(lambda on: self._save_flag("autoplay_enabled", on))
        lay.addWidget(_toggle(self.chk_autoplay))

        lay = self._card("Avisos y segundo plano")
        self.chk_notify = QCheckBox("Avisar al cambiar de canción")
        self.chk_notify.setChecked(bool(load_settings().get("notify_track_change", True)))
        self.chk_notify.toggled.connect(lambda on: self._save_flag("notify_track_change", on))
        lay.addWidget(_toggle(self.chk_notify))
        self.chk_tray = QCheckBox("Seguir sonando al cerrar la ventana")
        self.chk_tray.setChecked(bool(load_settings().get("close_to_tray", False)))
        self.chk_tray.toggled.connect(lambda on: self._save_flag("close_to_tray", on))
        lay.addWidget(_toggle(self.chk_tray, "La aplicación queda junto al reloj de Windows."))
        self.chk_discord = QCheckBox("Mostrar en Discord lo que escucho")
        self.chk_discord.setChecked(bool(load_settings().get("discord_rpc", True)))
        self.chk_discord.toggled.connect(self._discord_toggled)
        lay.addWidget(_toggle(self.chk_discord))

    # --- Apariencia
    def _page_look(self, current_theme: str):
        lay = self._card("Color")
        # El selector real es un desplegable oculto; las muestras de color lo controlan.
        self.theme_combo = NoWheelComboBox()
        self.theme_combo.setVisible(False)
        for key, cfg in THEME_CONFIGS.items():
            self.theme_combo.addItem(cfg["name"], key)
        t_idx = self.theme_combo.findData(current_theme)
        if t_idx >= 0:
            self.theme_combo.setCurrentIndex(t_idx)
        lay.addWidget(self.theme_combo)
        self.swatches = {}
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        for i, (key, cfg) in enumerate(THEME_CONFIGS.items()):
            sw = QPushButton("")
            sw.setObjectName("Swatch")
            sw.setCheckable(True)
            sw.setToolTip(cfg["name"])
            sw.setProperty("noRetheme", True)  # su color propio no debe adaptarse al tema activo
            sw.setCursor(Qt.PointingHandCursor)
            sw.setFixedSize(36, 36)
            sw.setStyleSheet(
                f"QPushButton#Swatch {{ background-color: {cfg['accent']}; }}"
            )
            sw.setChecked(key == current_theme)
            sw.clicked.connect(lambda _=False, k=key: self._pick_theme(k))
            grid.addWidget(sw, i // 6, i % 6)
            self.swatches[key] = sw
        grid.setColumnStretch(6, 1)
        lay.addLayout(grid)
        self.theme_name_lbl = _hint(THEME_CONFIGS.get(current_theme, {}).get("name", ""))
        lay.addWidget(self.theme_name_lbl)
        self.chk_dynamic = QCheckBox("La barra de reproducción toma el color de la portada")
        self.chk_dynamic.setChecked(bool(load_settings().get("dynamic_accent", False)))
        self.chk_dynamic.toggled.connect(self._dynamic_toggled)
        lay.addWidget(_toggle(self.chk_dynamic))

        lay = self._card("Tamaño y lectura")
        self.scale_combo = NoWheelComboBox()
        for label, value in (("Normal", 1.0), ("Grande", 1.15), ("Muy grande", 1.3)):
            self.scale_combo.addItem(label, value)
        current_scale = float(load_settings().get("ui_scale", 1.0) or 1.0)
        idx_scale = min(range(3), key=lambda i: abs(self.scale_combo.itemData(i) - current_scale))
        self.scale_combo.setCurrentIndex(idx_scale)
        self._scale_at_start = self.scale_combo.itemData(idx_scale)
        self.scale_combo.currentIndexChanged.connect(self._scale_changed)
        lay.addWidget(_row("Tamaño de la aplicación", self.scale_combo, "Agranda toda la letra y los botones. Se aplica al reiniciar."))
        self.btn_restart = _button("Reiniciar para aplicar el tamaño")
        self.btn_restart.setVisible(False)
        self.btn_restart.clicked.connect(lambda: self.window_ref.restart_app())
        lay.addWidget(self.btn_restart, alignment=Qt.AlignRight)
        self.chk_contrast = QCheckBox("Alto contraste")
        self.chk_contrast.setChecked(bool(load_settings().get("high_contrast", False)))
        self.chk_contrast.toggled.connect(self._contrast_toggled)
        lay.addWidget(_toggle(self.chk_contrast, "Textos y bordes más claros."))

    # --- Rendimiento
    def _page_performance(self):
        lay = self._card()
        self.chk_eco = QCheckBox("Modo ahorro (recomendado)")
        self.chk_eco.setChecked(eco())
        self.chk_eco.toggled.connect(set_eco)
        lay.addWidget(_toggle(self.chk_eco, "Gasta menos memoria y procesador. Se nota del todo al reiniciar."))
        self.chk_visualizer = QCheckBox("Barras animadas junto a la canción que suena")
        self.chk_visualizer.setChecked(visualizer_enabled())
        self.chk_visualizer.toggled.connect(set_visualizer)
        lay.addWidget(_toggle(self.chk_visualizer))

        lay = self._card("Animaciones", "Con la batería baja se reducen solas.")
        self.motion_seg = SegmentedControl([(k, motion.LEVEL_NAMES[k]) for k in motion.LEVELS], motion.stored_level())
        self.motion_seg.changed.connect(self._motion_changed)
        lay.addWidget(self.motion_seg)
        self.btn_calibrate = _button("Probar en mi equipo")
        self.btn_calibrate.clicked.connect(self._calibrate)
        lay.addWidget(_row("Elegir por mí", self.btn_calibrate, "Mide tu equipo y pone el nivel que mejor le va.", width=0))
        self.lbl_meter = _hint("")
        lay.addWidget(self.lbl_meter)
        self._meter = None
        self._meter_timer = QTimer(self)
        self._meter_timer.setInterval(2000)
        self._meter_timer.timeout.connect(self._update_meter)

    # --- Conexión y privacidad
    def _page_connection(self):
        lay = self._card()
        self.chk_offline = QCheckBox("Modo sin conexión")
        lay.addWidget(_toggle(self.chk_offline, "No usa internet: solo tu música descargada y tus listas."))
        self.chk_private = QCheckBox("Modo privado")
        self.chk_private.setChecked(bool(load_settings().get("private_mode", False)))
        self.chk_private.toggled.connect(lambda on: self._save_flag("private_mode", on))
        lay.addWidget(_toggle(self.chk_private, "Solo se conecta cuando tú buscas, descargas o escuchas un adelanto. No pide letras ni recomendaciones."))

    # --- Copias y espacio
    def _page_space(self):
        lay = self._card("Copia de seguridad", "Guarda tus listas, favoritos, artistas, ajustes y letras. Se hace una sola cada semana.")
        row = QHBoxLayout()
        self.btn_backup = _button("Guardar una copia...", "download.svg")
        self.btn_backup.clicked.connect(self.save_backup)
        self.btn_restore = _button("Restaurar una copia...", "refresh.svg")
        self.btn_restore.clicked.connect(self.restore_backup)
        row.addWidget(self.btn_backup)
        row.addWidget(self.btn_restore)
        row.addStretch()
        lay.addLayout(row)

        lay = self._card("Llevar tus listas a otro reproductor")
        row = QHBoxLayout()
        self.btn_export_m3u = _button("Exportar listas (M3U)...", "download.svg")
        self.btn_export_m3u.clicked.connect(self.export_m3u)
        self.btn_import_m3u = _button("Importar listas (M3U)...", "refresh.svg")
        self.btn_import_m3u.clicked.connect(self.import_m3u)
        row.addWidget(self.btn_export_m3u)
        row.addWidget(self.btn_import_m3u)
        row.addStretch()
        lay.addLayout(row)

        lay = self._card("Espacio que ocupa la aplicación", "Liberar espacio no borra tu música, tus listas ni tus letras.")
        self.space_grid = QGridLayout()
        self.space_grid.setHorizontalSpacing(14)
        self.space_grid.setVerticalSpacing(6)
        lay.addLayout(self.space_grid)

    # --- Actualizaciones
    def _page_updates(self):
        lay = self._card()
        row = QHBoxLayout()
        self.lbl_update_status = QLabel(f"Versión instalada: {__version__}")
        self.lbl_update_status.setObjectName("SettingsName")
        self.lbl_update_status.setWordWrap(True)
        row.addWidget(self.lbl_update_status, stretch=1)
        self.btn_check_updates = _button("Buscar actualizaciones", "refresh.svg")
        self.btn_check_updates.clicked.connect(self._check_updates)
        row.addWidget(self.btn_check_updates)
        lay.addLayout(row)
        lay.addWidget(_hint("Si hay una versión nueva, verás un botón azul arriba a la izquierda."))
        self.chk_auto_engine = QCheckBox("Mantener al día el descargador de canciones")
        self.chk_auto_engine.setChecked(bool(load_settings().get("ytdlp_auto_update", True)))
        self.chk_auto_engine.toggled.connect(lambda on: self._save_flag("ytdlp_auto_update", on))
        lay.addWidget(_toggle(self.chk_auto_engine, "yt-dlp se actualiza por separado. Déjalo activado."))

    # ------------------------------------------------------ cuenta de YouTube
    def _refresh_account(self):
        saved = load_settings().get("cookies_browser", "")
        on = saved in youtube_account.BROWSERS
        self.lbl_account.setText(f"Conectada con {youtube_account.name_of(saved)}" if on else "Descargas como invitado")
        if saved == youtube_account.CHROMIUM_KEY:
            hint = "Las descargas usan tu sesión de YouTube guardada en Chromium integrado."
        elif on:
            hint = "Las descargas usan la sesión de YouTube de ese navegador. No la cierres allí."
        else:
            hint = "No hace falta cuenta. Conéctala si YouTube te pide iniciar sesión o limita tu conexión."
        self.lbl_account_hint.setText(hint)
        self.btn_disconnect.setVisible(on)
        current = self.cookies_combo.currentData()
        missing = not youtube_account.installed(current)
        if current == youtube_account.CHROMIUM_KEY:
            self.btn_open_youtube.setText("Preparar Chromium" if missing else "Abrir Chromium")
        elif current == "firefox" and missing:
            self.btn_open_youtube.setText("Instalar Firefox")
        else:
            self.btn_open_youtube.setText("Abrir YouTube")

    def _account_result(self, text: str):
        self.lbl_account_result.setText(text)
        self.lbl_account_result.setVisible(bool(text))

    def _open_youtube(self):
        key = self.cookies_combo.currentData()
        if key == youtube_account.CHROMIUM_KEY:
            if self._chromium_worker is not None or self._account_worker is not None:
                return
            self.btn_open_youtube.setEnabled(False)
            self.btn_connect.setEnabled(False)
            self._account_result("Preparando Chromium integrado…")
            self._chromium_worker = worker = chromium_session.ChromiumLoginWorker(self)
            _ACTIVE_THREADS.add(worker)
            worker.status.connect(self._account_result)
            worker.done.connect(self._chromium_login_done)
            worker.finished.connect(lambda: _ACTIVE_THREADS.discard(worker))
            worker.start()
            return
        if key == "firefox" and not youtube_account.installed(key):
            QDesktopServices.openUrl(QUrl(youtube_account.FIREFOX_URL))
            self._account_result("Instala Firefox desde la página que se ha abierto, ábrelo una vez y vuelve aquí.")
        elif youtube_account.open_login(key):
            self._account_result("Inicia sesión en la ventana que se ha abierto y vuelve aquí para pulsar «Conectar».")
        else:
            self._account_result(f"No encuentro {youtube_account.name_of(key)}. Ábrelo tú, entra en youtube.com e inicia sesión.")

    def _chromium_login_done(self, state: str, message: str):
        self._chromium_worker = None
        self.btn_open_youtube.setEnabled(True)
        self.btn_connect.setEnabled(True)
        self._account_result(message or youtube_account.explain(youtube_account.CHROMIUM_KEY, state))
        if state == youtube_account.OK:
            self._save_value("cookies_browser", youtube_account.CHROMIUM_KEY)
            youtube_gate.allow_trial()
            if self.window_ref.batch_blocked:           # había canciones esperando: se prueban ya, con la cuenta
                self.window_ref.resume_batch()
        self._refresh_account()

    def _connect_account(self):
        if self._account_worker is not None or self._chromium_worker is not None:
            return
        self.btn_connect.setEnabled(False)
        self.btn_open_youtube.setEnabled(False)
        self.btn_connect.setText("Comprobando…")
        self._account_result("")
        self._account_worker = worker = youtube_account.SessionCheckWorker(self.cookies_combo.currentData(), self)
        _ACTIVE_THREADS.add(worker)
        worker.done.connect(self._account_checked)
        worker.finished.connect(lambda: _ACTIVE_THREADS.discard(worker))
        worker.start()

    def _account_checked(self, key: str, state: str):
        self._account_worker = None
        self.btn_connect.setEnabled(True)
        self.btn_open_youtube.setEnabled(True)
        self.btn_connect.setText("Conectar")
        self._account_result(youtube_account.explain(key, state))
        if state == youtube_account.OK:
            self._save_value("cookies_browser", key)
            youtube_gate.allow_trial()
            if self.window_ref.batch_blocked:           # había canciones esperando: se prueban ya, con la cuenta
                self.window_ref.resume_batch()
        self._refresh_account()

    def _disconnect_account(self):
        prev = load_settings().get("cookies_browser", "")
        self._save_value("cookies_browser", "")
        youtube_account.clear_session(prev)
        self._account_result("")
        self._refresh_account()

    def _on_yt_engine_changed(self, _index: int):
        engine = self.yt_engine_combo.currentData()
        self._save_value(chromium_downloader.DOWNLOAD_ENGINE_SETTING, engine)
        if engine in ("auto", "chromium"):
            youtube_gate.allow_trial()

    def _check_updates(self):
        self.lbl_update_status.setText("Buscando…")
        self.window_ref.check_updates(manual=True)

    def set_update_status(self, text: str):
        self.lbl_update_status.setText(text)

    def _dynamic_toggled(self, on: bool):
        self._save_flag("dynamic_accent", on)
        self.window_ref._update_live_accent()

    def _contrast_toggled(self, on: bool):
        """Se aplica al instante y se pregunta «¿se ve bien?»: si nadie responde en 10 s, se deshace solo."""
        from ui.keep_change import ask_keep_change
        self.window_ref.set_high_contrast(on)
        if self._asking_contrast:
            return
        self._asking_contrast = True
        try:
            keep = ask_keep_change(self.window_ref, "Se ha " + ("activado" if on else "desactivado") + " el alto contraste.")
        finally:
            self._asking_contrast = False
        if not keep:
            self.chk_contrast.blockSignals(True)
            self.chk_contrast.setChecked(not on)
            self.chk_contrast.blockSignals(False)
            self.window_ref.set_high_contrast(not on)

    # ------------------------------------------------------- animaciones y consumo
    def _motion_changed(self, key: str):
        motion.set_level(key)
        if self.window_ref is not None and hasattr(self.window_ref, "notify"):
            self.window_ref.notify(f"Animaciones: {motion.LEVEL_NAMES[key].lower()}")

    def showEvent(self, event):
        if hasattr(self, "_meter_timer"):
            self._meter = perf.CpuMeter()
            self._update_meter()
            self._meter_timer.start()         # solo mientras esta ventana se ve
        super().showEvent(event)

    def hideEvent(self, event):
        if hasattr(self, "_meter_timer"):
            self._meter_timer.stop()
        super().hideEvent(event)

    def _update_meter(self):
        if self._meter is None:
            self._meter = perf.CpuMeter()
        cpu = self._meter.read()
        self.lbl_meter.setText(f"Ahora mismo: {cpu:.1f} % de CPU · {perf.memory_mb():.0f} MB de memoria")

    def _calibrate(self):
        from ui.calibrate import run_calibration
        self.btn_calibrate.setEnabled(False)
        self.btn_calibrate.setText("Midiendo...")

        def done(level_key: str, cpu: float):
            self.btn_calibrate.setEnabled(True)
            self.btn_calibrate.setText("Probar en mi equipo")
            self.motion_seg.set_current(level_key)
            if self.window_ref is not None and hasattr(self.window_ref, "notify"):
                self.window_ref.notify(f"Listo: tu equipo va bien con animaciones {motion.LEVEL_NAMES[level_key].lower()} "
                                       f"({cpu:.0f} % de CPU en la prueba)")

        run_calibration(self.window_ref, done)

    @staticmethod
    def _save_value(name: str, value):
        set_setting(name, value)

    @staticmethod
    def _save_flag(name: str, value: bool):
        set_setting(name, bool(value))

    # ------------------------------------------------------------- tamaño
    def _scale_changed(self, _index: int):
        set_setting("ui_scale", float(self.scale_combo.currentData()))
        self.btn_restart.setVisible(abs(self.scale_combo.currentData() - self._scale_at_start) > 0.01)

    # ------------------------------------------------------------- tema
    def _pick_theme(self, key: str):
        for k, sw in self.swatches.items():
            sw.setChecked(k == key)
        self.theme_name_lbl.setText(THEME_CONFIGS[key]["name"])
        idx = self.theme_combo.findData(key)
        if idx >= 0:
            self.theme_combo.setCurrentIndex(idx)

    def _discord_toggled(self, on: bool):
        self._save_flag("discord_rpc", on)
        try:
            from services.discord_service import DiscordRPCService
            if not on:
                DiscordRPCService.get_instance().clear_presence()
                DiscordRPCService.get_instance().stop()
            else:
                DiscordRPCService.get_instance().start()
                win = self.window()
                if win and hasattr(win, "_update_discord_rpc"):
                    win._update_discord_rpc()
        except Exception:
            pass

    def refresh_download_dir(self):
        self.lbl_download_dir.setText(str(get_download_dir()))
        self.refresh_space()

    # ------------------------------------------------------------ espacio
    def refresh_space(self):
        while self.space_grid.count():
            w = self.space_grid.takeAt(0).widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        rows = storage_service.usage()
        total = sum(r["bytes"] for r in rows)
        for i, r in enumerate(rows):
            if r["bytes"] == 0:
                continue
            name = QLabel(r["name"])
            name.setToolTip(r["hint"])
            name.setObjectName("SettingsName")
            size = QLabel(storage_service.format_bytes(r["bytes"]))
            size.setObjectName("SettingsHint")
            size.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.space_grid.addWidget(name, i, 0)
            self.space_grid.addWidget(size, i, 1)
            if r["clearable"]:
                btn = _button("Liberar")
                btn.setMinimumHeight(28)
                btn.clicked.connect(lambda _=False, k=r["key"], n=r["name"]: self._free(k, n))
                self.space_grid.addWidget(btn, i, 2)
        self.space_grid.setColumnStretch(0, 1)
        n = self.space_grid.rowCount()
        tot = QLabel(f"Total: {storage_service.format_bytes(total)}")
        tot.setObjectName("SettingsHint")
        self.space_grid.addWidget(tot, n, 0, 1, 3)

    def _free(self, key: str, name: str):
        freed = storage_service.clear(key)
        if self.window_ref is not None and hasattr(self.window_ref, "notify"):
            self.window_ref.notify(f"Liberados {storage_service.format_bytes(freed)} ({name})")
            if key in ("biblioteca",):
                self.window_ref.rescan_library()
        self.refresh_space()

    # ------------------------------------------------------ copia de seguridad
    def export_m3u(self):
        folder = QFileDialog.getExistingDirectory(self, "¿Dónde guardo las listas?", str(get_download_dir()))
        if not folder:
            return
        try:
            result = m3u_service.export_all(folder)
        except Exception as e:
            show_message(self, "No se pudieron exportar las listas", str(e))
            return
        extra = f" ({result['omitidas']} sin descargar no se incluyen)" if result["omitidas"] else ""
        self.window_ref.notify(f"{result['listas']} listas exportadas con {result['canciones']} canciones{extra}")

    def import_m3u(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Elige listas M3U", str(get_download_dir()), "Listas (*.m3u *.m3u8)")
        if not paths:
            return
        result = m3u_service.import_files(paths)
        if not result["listas"]:
            show_message(self, "No se importó nada", "No se encontró ninguna canción de tu equipo en esos archivos.")
            return
        self.window_ref.refresh_playlists_sidebar()
        self.window_ref.notify(f"{result['listas']} listas importadas con {result['canciones']} canciones")

    def save_backup(self):
        path, _ = QFileDialog.getSaveFileName(self, "Guardar copia de seguridad", backup_service.default_backup_name(),
                                              "Copia de seguridad (*.zip)")
        if not path:
            return
        try:
            n = backup_service.create_backup(path)
        except Exception as e:
            show_message(self, "No se pudo guardar la copia", str(e))
            return
        self.window_ref.notify(f"Copia guardada ({n} archivos)")
        self.window_ref.celebrate("copia")

    def restore_backup(self):
        path, _ = QFileDialog.getOpenFileName(self, "Elegir una copia de seguridad", "", "Copia de seguridad (*.zip)")
        if not path:
            return
        info = backup_service.inspect_backup(path)
        if info is None:
            show_message(self, "Ese archivo no sirve", "No es una copia de seguridad de esta aplicación.")
            return
        if not ask_confirm(self, "Restaurar la copia",
                           "Se sustituirán tus listas, favoritos, artistas, ajustes y letras por los de la copia. "
                           "Antes se guarda una copia de lo que tienes ahora, por si te arrepientes.\n\n"
                           "La aplicación se reiniciará. ¿Continuar?", ok="Restaurar"):
            return
        try:
            backup_service.restore_backup(path)
        except Exception as e:
            show_message(self, "No se pudo restaurar", str(e))
            return
        self.accept()
        self.window_ref.restart_app()
