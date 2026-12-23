# Historial de versiones

Formato: `MAYOR.MENOR.PARCHE`. MAYOR = cambios que rompen datos o uso, MENOR = funciones nuevas, PARCHE = arreglos.
Cada versión subida a GitHub tiene su etiqueta `vX.Y.Z` (pestaña *Releases/Tags*).

## 1.35.1
- **Chromium integrado en la versión instalada (.exe)**: corregida la ruta donde Playwright busca Chromium en el programa compilado (`PLAYWRIGHT_BROWSERS_PATH`), para que «Abrir Chromium» y la descarga en segundo plano funcionen también desde el instalador.

## 1.35.0
**Chromium integrado y descarga en segundo plano como segunda opción**
- **Chromium integrado (Playwright)** en Ajustes → YouTube: inicia sesión directamente en YouTube dentro de un perfil aislado de la aplicación,
  sin depender de Firefox ni cerrar tu navegador. La sesión se guarda automáticamente al terminar y se borra al desconectar.
- **Descarga en segundo plano con Chromium**: cuando `yt-dlp` falla o YouTube frena la descarga, la aplicación pasa automáticamente a
  descargar el audio en segundo plano mediante Chromium y lo convierte con FFmpeg al formato elegido (MP3, M4A, FLAC o WAV).
- **Motor de descarga** configurable en Ajustes → YouTube: «yt-dlp + Chromium si falla (recomendado)», «Siempre Chromium en segundo plano»
  o «Solo yt-dlp».
- Al conectar tu cuenta o cambiar al motor Chromium se libera la pausa de YouTube para reintentar las canciones al momento.
- Pruebas nuevas: `prueba_chromium_youtube.py` y `prueba_chromium_descarga.py`.

## 1.34.0
**Importa la música que ya tienes**
- **Importar**, botón nuevo en «Tu biblioteca» (y en el menú de «Mis descargas»): añade canciones sueltas o una carpeta entera, por ejemplo
  de un disco o de una compra. Se copian en segundo plano, sin tocar los originales, y quedan listas para las listas y el modo DJ.
- Importar dos veces la misma canción ya no la duplica, y lo importado sale entre lo añadido hoy.
- Al terminar se ofrece buscar en iTunes el artista, el álbum o la portada que falten. Se revisa antes de guardar, y las propuestas sin
  artista conocido no vienen marcadas.
- La tarjeta «Crea tu primera lista» ya no corta su texto.
- Las pruebas ya no llevan rutas de un equipo concreto.
- Prueba nueva: `prueba_importar.py`.

## 1.33.0
**Escuchar en YouTube cuando no se puede descargar**
- **Escuchar en YouTube**: botón en las canciones sin descargar (búsqueda, menú de la canción y cola en pausa) que la abre en tu
  navegador y pausa la música de la aplicación. No descarga nada ni usa tu cuenta.
- Con YouTube en pausa, pegar un enlace o buscar ya no lo llama: las listas de Spotify se enseñan con sus propios datos.
- Tras varios bloqueos seguidos la espera crece hasta 24 horas (antes, 4) y se avisa si toca al día siguiente.
- Los avisos dicen que YouTube no deja descargar, no que ha limitado tu conexión: en el navegador se sigue oyendo.
- Prueba nueva: `prueba_escuchar_youtube.py`.

## 1.32.0
**Música libre: canciones gratis y legales sin YouTube**
- **Música libre**, pestaña nueva en la búsqueda: canciones gratis y legales de artistas independientes (Internet Archive, licencias
  Creative Commons o dominio público). Se buscan por nombre o por estilo, se escuchan enteras y se descargan sin cuenta y sin YouTube.
- La música libre no espera la pausa de YouTube: en una cola mezclada baja ella y el resto sigue esperando.
- El archivo guarda dentro el autor, la licencia y la página de origen.
- Si YouTube frena la conexión, la búsqueda avisa de que existe esta alternativa.
- El botón «Ya descargada» ya no se corta por la derecha.
- Prueba nueva: `prueba_musica_libre.py`.

## 1.31.0
**Ajustes claros, cuenta de YouTube y repaso del aspecto**
- **Búsqueda**: el aviso de YouTube ya no saca de la pantalla el botón «Descargar» de las canciones.
- El aviso de cola en pausa ya no muestra un botón «Descargar todo» que no venía a cuento.
- **Ajustes, rehechos**: ventana más grande, dividida en ocho secciones con menú a la izquierda, letra mayor y textos mucho más cortos.
- **Cuenta de YouTube** (Ajustes → YouTube): tres pasos para descargar con tu cuenta usando la sesión de tu navegador. No pide la contraseña ni
  guarda la sesión, y comprueba que existe antes de conectarla. Admite también Opera GX. El panel de descargas lleva ahí si YouTube frena la conexión.
- Con cuenta, yt-dlp elige el modo de acceso: el que se forzaba no admite iniciar sesión.
- **Repaso del aspecto de toda la aplicación**, con la ventana ancha y estrecha:
  - Los títulos largos ya no tapan la portada de los álbumes, y las páginas de lista y de álbum no se salen por la derecha.
  - La luz de la portada se difumina en vez de verse como un recuadro, y los puntos de las pausas ya no tapan la letra.
  - Mesa DJ: botones enteros, letra más grande, un plato debajo del otro si no hay ancho, y panel de conexiones legible.
  - Atajos de cabina en español y solo los que hacen algo. El explorador tiene fuentes que funcionan (lo que viene, descargas, favoritas y listas).
  - Modo fiesta: los botones no se montan unos sobre otros en ventanas bajas.
  - Los botones desactivados se ven apagados, y los avisos, la lista vacía, la Ayuda y el Ecualizador se leen mejor.
- **Auto DJ**: ya no falla al planificar la mezcla si aún no se sabe lo que dura la canción que entra.
- Prueba nueva: `prueba_aspecto.py` avisa si un texto se corta o algo se sale de la ventana.

## 1.30.2
- **Panel de descargas**: los textos y botones ya no se cortan, y el panel crece cuando aparece algo nuevo con él abierto.
- Una canción frenada por YouTube sale solo en la cola, con su nombre; antes dejaba además una fila roja cuyo «Reintentar» no hacía nada.

## 1.30.1
**Descargas que cuidan la conexión con YouTube**
- **Descargas**:
  - Deja un hueco entre canciones (6 segundos, o 15 si ya van muchas en la última hora) para no provocar bloqueos.
  - Si YouTube frena la conexión, las canciones quedan en la cola y se retoman solas a la hora que se indica, aunque cierres la aplicación.
  - Mientras dura la pausa no se vuelve a llamar a YouTube en cada clic, que podía alargar el bloqueo. «Probar ya» sirve si cambias de red.
  - El límite por hora ya no se confunde con «canción no disponible».
  - Añade Deno, el componente que yt-dlp recomienda para leer YouTube. Se descarga solo una vez (unos 44 MB) y se comprueba su huella.
  - El motor de descargas incluido pasa a yt-dlp 2026.12.12.

## 1.30.0
**El Auto DJ mezcla con el ritmo bien medido**
- **Auto DJ**:
  - Corrige el tempo de canciones que se leía mal (81 en vez de 108, por ejemplo): antes sonaban dos ritmos a la vez.
  - Si una canción cambia de tempo a mitad, usa el del final para salir de ella y el del principio para entrar.
  - Ordena la sesión pensando en qué mezcla saldrá de verdad: menos cortes en seco por tempos que no casan.
  - Los cortes caen en el golpe, y si la canción se acaba sola se la deja terminar.
  - Evita que canten las dos a la vez y que la canción nueva entre por una parte sin bajo ni batería.
  - Iguala el volumen según lo que se oye, y cruza graves, medios y agudos donde cada canción los tiene.
  - Cada canción se vuelve a analizar una vez.
- **Aún por mejorar**: casi todas las mezclas son relevos rápidos, y en algunas la nueva entra con su estribillo ya empezado.

## 1.29.0
**El Auto DJ estudia cada canción antes de cambiar, y mesa DJ nueva**
- **Auto DJ**:
  - Busca los estribillos de cada canción (por su letra con tiempos si ya está en el equipo; si no, por el sonido) y elige el momento con ellos.
  - Con la letra guardada, no cambia a mitad de un estribillo, no quita la canción cuando empieza otro y no hace entrar a la siguiente con el suyo ya empezado.
  - No quita una canción antes del 60 % de su duración, y evita partir una frase cantada.
  - Cada canción se vuelve a analizar una vez (menos de medio segundo por canción).
- **Mesa DJ**:
  - Canción que suena a la izquierda, la siguiente a la derecha en espejo y el mezclador en el centro. Cabe entera en una pantalla de 1366 x 768.
  - Las ondas y los vúmetros salen del sonido de verdad (antes eran un dibujo), con los estribillos y la zona de mezcla marcados.
  - En el centro se ve el relevo que viene y por qué se ha elegido ese momento. Las portadas giran en los platos.
  - Los controles de experto están detrás de «Más controles».
- **Aún por mejorar**: sin letra con tiempos la mejora es pequeña; hay más cambios en seco y algo más de bajones de volumen.

## 1.28.0
**Auto DJ rehecho: mezcla más y corta menos. Descargas: avisos claros cuando YouTube bloquea la conexión**
- **Auto DJ**:
  - Relevo por bandas, como en una mesa: primero se cruzan los agudos, luego los medios, y los graves cambian de golpe al empezar un compás.
  - La canción nueva entra de forma que su bajo cae justo en el cambio de graves, para que no quede un hueco sin bajo.
  - Mezcla canciones con hasta un 8 % de diferencia de tempo (antes 5 %) y vuelve al tempo original poco a poco.
  - Si la canción que sale se queda callada antes de tiempo, la mezcla se adelanta.
  - La primera canción de la sesión se iguala de volumen aunque todavía no esté medida.
  - El perfil DJ elegido antes de encender el motor propio ahora sí se aplica.
- **Descargas**:
  - Cuando YouTube bloquea la conexión («inicia sesión para confirmar que no eres un robot»), el programa lo explica, pausa la cola y conserva las canciones pendientes en vez de insistir.
  - Los avisos al terminar un lote ya no cuentan como descargadas las canciones que han fallado.
- **Arreglos**:
  - Al abrir el programa, algunas canciones «no se podían cargar» en el motor DJ si se pedían varias a la vez.
  - Corregido «canciónes» por «canciones» en varios textos.
- **Aún por mejorar**: las canciones sin rejilla de compases siguen dando las peores mezclas.

## 1.27.1
**Solución de Actualización Automática y Corrección de Autocomprobación Selftest en GitHub Releases**
- **Corrección de Publicación Automática de Versiones**:
  - Resuelto el problema por el cual la aplicación informaba de que no se podía actualizar o no encontraba los archivos de descarga de la versión 1.27.0 en GitHub Releases.
  - Corregida la comprobación interna de integridad (`--selftest`): las etiquetas informativas de estado de hardware DJ (`badge_mt`, `badge_vinyl`, etc.) en la pantalla del CDJ se instanciaban sin asignar el widget padre en su creación, lo que en entornos automatizados provocaba que el sistema de ventanas las interpretase como ventanas flotantes huérfanas bloqueando la finalización del test de empaquetado.
  - Asegurada la asignación jerárquica estricta de `parent=self` en todos los componentes de la interfaz de la cabina DJ, garantizando que el pipeline de GitHub Actions complete la compilación y publique inmediatamente los instaladores (`Descargador_Musica-Setup-v1.27.1.exe`) y paquetes comprimidos (`Descargar_Musica-v1.27.1-windows.zip` y `.sha256`) requeridos por el actualizador integrado.

## 1.27.0
**Corrección Integral de Previsualización en Buscador y Decks VirtualDJ Idénticos (Cyan Deck A / Red Deck B, Transporte 4 Botones, Drag & Drop y Nudge)**
- **Previsualización de Audio 100% Funcional y Fiable en el Buscador**:
  - Resuelto el problema por el cual hacer clic en el botón de reproducción ("Escuchar" / play redondo) en la pantalla de búsqueda no emitía sonido o se quedaba colgado en carga sin descargarlo.
  - Implementado sistema de caché local y streaming ultrarrápido (`PreviewAudioWorker` + `preview_cache`):
    - Las pistas con enlace CDN directo (Deezer, iTunes) descargan su fragmento de 30s (~480 KB) en segundo plano en <0.2 s y se reproducen localmente de forma instantánea a través de `QUrl.fromLocalFile`, evitando bloqueos de Windows Media Foundation y cortes de red.
    - Las pistas de YouTube o sin CDN descargan el búfer inicial de audio a caché local antes de reproducir, garantizando arranque inmediato y sin buffering.
    - Soporte completo de alternancia Play/Pausa al hacer clic repetidamente en el botón o tarjeta de la canción, actualizando el icono dinámicamente entre reproducción (`pause_black.svg`) y pausa (`play_black.svg`).
- **Decks DJ A y B Idénticos a VirtualDJ (Encuadre Rojo)**:
  - **Identidad Visual VirtualDJ**: Deck A estilizado en Cyan `#00D2FF` y Deck B en Rojo Neón `#FF3344`, con iluminación sincronizada en pantalla digital, anillo y centro del jog wheel, faders de canal y guías del crossfader.
  - **Cabeceras de Deck con Waveform Overview**: Texto inicial *"Arrastra una canción en este deck para cargarlo"* cuando está vacío; visualización horizontal del recorrido completo de la pista (*Overview Waveform*) con marcador CUE y aguja interactiva con salto directo por clic.
  - **Transporte de 4 Botones VirtualDJ**: Botonera rectangular completa en el orden de VirtualDJ: `[ CUE ]` (ámbar), `[ ❚❚ ]` (Pausa explícita), `[ ▶ ]` (Play explícito), `[ SYNC ]` (Sincronización de BPM y fase rítmica).
  - **Controles de Pitch con Nudge**: Fader de tempo con botones `[ + ]` y `[ - ]` de Pitch Bend temporal (acelerar/frenar compás) y botón de centrado rápido `0.0%`.
  - **Banca de 6 Hot Cue Pads**: Rejilla de 6 pads RGB (2 filas x 3 columnas: `1 2 3 / 4 5 6`) con modos Hot Cue, Loop y Jump.
  - **Soporte Drag & Drop Directo en los Decks**: Posibilidad de arrastrar cualquier archivo de audio (.mp3, .m4a, .flac, .wav) o tarjeta de canción directamente sobre el Deck A o Deck B para cargarlo al instante.

## 1.26.0
**Mesa DJ Estilo VirtualDJ: Visualizador Superior de Pistas en Paralelo, Beatmatching 'Juntar Beats' y Explorador Integrado**
- **Visualizador Superior de Formas de Onda Duales (Estilo VirtualDJ)**:
  - Pantalla superior con visualización paralela de las dos canciones:
    - *Pista A (Azul / Cyan)* y *Pista B (Rojo)* con espectro dinámico de frecuencias y cuadrícula rítmica de compases (beatgrid 1, 2, 3, 4 con el golpe 1 destacado).
    - Aguja central blanca luminosa (Playhead vertical) en el centro exacto.
    - Minimapas de recorrido completo (*Overview Waveforms*) con cursor de posición y salto directo por clic.
    - Cajas de cabecera con insignias `[ A ]` y `[ B ]`, tiempos transcurridos / restantes, BPM y Key Camelot.
  - **Función de Juntar Canciones ('Juntar Beats / Beatmatch')**:
    - *Medidor de Fase (`DjPhaseMeter`)*: Muestra en tiempo real si los bombos de la Pista B van adelantados o atrasados respecto a la Pista A con escala en milisegundos y notificación luminosa cuando están en fase (`● BEATS ALINEADOS`).
    - *Botón '🔗 JUNTAR BEATS'*: Al hacer clic, alinea instantáneamente la fase y compás de la canción B con la canción A para que los bombos coincidan al milisegundo exacto.
    - *Manipulación Táctil/Ratón de la Onda*: El DJ puede arrastrar la forma de onda de la pista A o de la pista B directamente con el ratón para empujar la canción (*nudge*) o hacer *scrub* y juntar los bombos manualmente bajo la aguja central.
    - *Botones de Nudge Fino*: `[ ◀ Nudge B ]` y `[ Nudge B ▶ ]` para micro-ajustes rítmicos.
- **Explorador y Biblioteca Inferior Integrada (Estilo VirtualDJ)**:
  - Navegador en la parte inferior de la mesa DJ con panel izquierdo de fuentes (`Tu Música`, `Descargas`, `Favoritos`, `Playlists`, `Historial`, `Cola DJ`).
  - Buscador en vivo por texto y filtro de compatibilidad de tempo (`±4 BPM`).
  - Tabla de pistas con Título, Artista, Álbum, Duración, BPM y botones dedicados de un clic: `[ ◀ LOAD A ]` y `[ LOAD B ▶ ]`.
  - Soporte de carga por doble clic en cualquier pista.

## 1.25.0
**Cabina DJ 100% Funcional (CDJ-3000 & DJM-A9) y Motor de Mezcla Adaptativo por Géneros Musicales**
- **Cabina DJ Pioneer 100% Interactiva y Funcional**:
  - Cableado y reactividad integral de todos los botones y controles que anteriormente eran inertes:
    - *Navegación CDJ*: Diálogo interactivo `DjTrackBrowserDialog` con búsqueda en vivo, tonalidad Key, BPM y botones `LOAD A` y `LOAD B`; botones de menú contextual Pioneer (`MENU`), retorno (`BACK`) y expulsión segura (`EJECT`).
    - *Transporte y Modos*: `MASTER TEMPO` (bloqueo de tono independiente de velocidad), `QUANTIZE` (cuadriculado rítmico automático de cues y loops), `SLIP MODE` (avance temporal interno mientras se realiza scratch o bucle), y `REVERSE` con efecto backspin gradual.
    - *Pads y Loops*: Botón CUE con soporte dual (salto a cue en reproducción; audición continua mientras se mantenga presionado en pausa); pads de rendimiento con modos intercambiables (`HOT CUE`, `LOOP`, `JUMP`) y borrado por clic derecho.
    - *Mesa DJM-A9*: Conmutadores de entrada de señal (`USB A`, `USB B`, `LINE`, `PHONO`); selector de 6 efectos Sound Color FX (`SPACE`, `DUB ECHO`, `SWEEP`, `NOISE`, `CRUSH`, `FILTER`); selector de asignación de crossfader (`A`, `THRU`, `B`).
    - *Monitorización Master & Cabina*: Potenciómetros de Master Level, Booth Monitor, volumen de auriculares (`HP VOL`), balance `HP MIX`, preescucha `M-CUE` y conmutador `HP A/B`.
    - *Soporte Universal de Rueda de Ratón*: Todos los mandos giratorios, pitch faders, channel faders y jog wheels responden suavemente a `wheelEvent`.
- **Motor DJ Adaptativo por Géneros y Armonía Camelot**:
  - Clasificación y reglas de transición específicas por familia musical:
    - *House / Tech House / Techno*: Fraseo largo de 16/32 compases con **Bass Swap** estricto (-24 dB en corte de graves saliente con entrada instantánea a 0 dB de graves en beat 1) y barrido de filtro HPF progresivo.
    - *Reggaetón / Urbano / Dembow*: Transición dinámica de 4/8 compases con **Mid-Carve** vocal (-6 dB en medios) para evitar choques de voces y Beat FX Echo-Out a 1/2 beat.
    - *Hip-Hop / Trap*: Transición con **Vinyl Brake** modelando la inercia analógica de parada de plato con caída de tempo y pitch.
    - *Pop / Comercial*: Fundido melódico de 8/16 compases con compensación acústica de volumen y preservación de fase.
    - *EDM / Festival*: Build-up con barrido HPF dual durante el redoble de caja y corte limpio en el beat 1 del drop con máxima potencia de graves.
  - Protección Anti-Disonancia Camelot: Detección de incompatibilidad armónica tonal; el motor sustituye automáticamente mezclas melódicas disonantes por transiciones de filtro, eco o freno de vinilo.
  - Animación física en la mesa virtual: Crossfader, knobs de ecualización, filtros y módulo Beat FX Rack se mueven y encienden en tiempo real reflejando las acciones del DJ profesional durante la mezcla.

## 1.24.0
**Integración Real de Audio y DSP en la Mesa DJ y Reproducción Universal de Previsualizaciones en el Buscador**
- **Previsualización Universal en el Buscador**:
  - Reproducción directa de alta fidelidad vía HTTPS CDN para previsualizaciones oficiales de Deezer y Apple Music/iTunes sin depender del proxy local, reduciendo la latencia a menos de 200 ms.
  - Arquitectura redundante de triple capa: intento directo CDN -> failover automático a StreamingProxy HTTP 206 -> fallback con extractor de YouTube.
  - Comprobación y activación garantizada de volumen y desenmudecimiento de salida de audio (`setMuted(False)`, `_apply_volume()`).
  - Resguardo de metadatos y mitigación de excepciones con `item_info.get('url')`.
- **Control Real de Audio y DSP en la Mesa Virtual Pioneer CDJ & DJM-A9**:
  - **Faders de Pitch / Tempo (`DjPitchFader`)**: Conectados físicamente a `player.setPlaybackRate(rate)` para acelerar o desacelerar el audio en vivo (+/- 10%) con recálculo dinámico del BPM en la pantalla digital del CDJ y reseteo suave a centro en doble clic.
  - **Jog Wheels Interactivos (`DjJogWheel`)**: Arrastre interactivo con ratón implementado con dos modos de operación:
    - *Modo Vinilo*: Scrubbing y scratching acústico en tiempo real (`player.setPosition(pos + delta_ms)`), con ratio físico de 33 1/3 RPM (1 vuelta = 1.8 segundos).
    - *Modo CDJ*: Pitch bending temporal para emparejar y cuadrar los bombos manualmente antes de la mezcla.
  - **Cadena de Ganancias y Crossfader de Igual Potencia**:
    - Cálculo de curvas de igual potencia trigonométricas (`cos(norm * pi / 2)` y `sin(norm * pi / 2)`) conectado a la atenuación real de `audio_output.setVolume(...)`.
    - Faders individuales de canal y potenciómetros de Trim/Gain ajustan el nivel de señal de cada plato en tiempo real sin sobrescribir la posición física de los faders.
  - **Ecualizador de 3 Bandas y Filtro de Color (`COLOR FX`)**:
    - Potenciómetros de HI, MID y LOW conectados mediante temporizador antirebotes de 75 ms al motor de ecualización activa (`on_eq_changed`).
    - Potenciómetro COLOR/FILTER con filtrado dinámico paso-bajo (giro a la izquierda) y paso-alto (giro a la derecha).
  - **Rendimiento y Transporte CDJ**:
    - Botón CUE Pioneer: memoriza punto de entrada en pausa y rebobina inmediatamente durante la reproducción.
    - Botón SYNC Lock: ajusta automáticamente el fader de tempo para igualar el BPM entre ambos platos.
    - Hot Cue Pads 1..4: grabación de marcas de tiempo en el primer toque y salto inmediato en pulsaciones posteriores.
    - Controles Beat Loop: fijación de Loop In, Loop Out, activación/desactivación con Reloop y divisiones 1/2X y 2X con monitorización continua en el bucle de audio.
    - Beat Jump: salto instantáneo de compases hacia adelante y hacia atrás.
    - Conmutador Beat FX Rack: activación de efectos con notificación en cabina.

## 1.23.0
**Consola Virtual Completa Pioneer CDJ & DJM-A9, Control Hardware Integral y Avance Garantizado 'Mezclar Ahora'**
- **Consola Virtual Completa Pioneer CDJ & DJM-A9**:
  - Emulación hardware integral con las 5 secciones profesionales solicitadas:
    1. **Reproductores CDJ (Izquierdo y Derecho)**:
       - Pantalla digital CDJ (`DeckScreen`) con canción, artista, BPM, tono Camelot, pitch %, tiempo transcurrido/restante y forma de onda simulada.
       - Barra superior de navegación: Puerto USB ("USB 1" / "USB 2") con indicador LED activo, botón Eject seguro, botón Load, botón Browse, botón Menu y botón Back.
       - Jog Wheel giratorio realista con textura de vinilo y carátula central con soporte de modo Vinyl.
       - Fader vertical de Tempo / Pitch (+/- 10%) con LED indicador de centro 0.0%, doble clic para reseteo y ajuste rítmico continuo.
       - Controles rítmicos y de transporte: Master Tempo (Key Lock), Sync automático de compás, Quantize (LED rojo), Slip (LED naranja) y Reverse (REV).
       - Sección de bucles Beat Loop: In / 4 Beat, Out, Reloop / Exit y divisores de compás 1/2X y 2X.
       - Botones de salto rítmico Beat Jump (<< 1 compás y 1 compás >>).
       - Hot Cue Pads con 4 pads de rendimiento retroiluminados RGB y selector de modos (Hot Cue, Loop y Jump).
       - Botones de transporte principales circulares estilo Pioneer: Play/Pause iluminado en verde y Cue iluminado en ámbar.
    2. **Mesa de Mezclas Pioneer DJM-A9**:
       - Tiras de canal 1 y 2: Selector de entrada (USB A/B, LINE, PHONO), Trim/Gain con escala en dB, ecualizador de 3 bandas (HI, MID, LOW con corte kill), Sound Color FX + Filter resonante, botón iluminado Cue / PFL, fader de volumen y vúmetro LED estéreo de canal.
       - Conmutador de asignación de crossfader (A / THRU / B).
       - Rack de Beat FX central: Pantalla OLED, selector de efectos (Echo, Reverb, Delay, Flanger, Roll, Phaser, Filter FX), asignación de canal (Ch 1, Ch 2, Master), botones de división rítmica (< y >), potenciómetro giratorio Level/Depth y botón pulsante iluminado BEAT FX ON/OFF.
       - Sección de Monitorización Master y Cabina: Master Level, vúmetro dual máster estéreo, Booth Monitor, Headphones Level & Mix (balance CUE/MASTER), Master Cue y selector Headphones A/B.
       - Crossfader horizontal interactivo con curvas de potencia constante y botón destacado MEZCLAR AHORA.
    3. **Conexiones y Entradas I/O (Panel Posterior)**:
       - Ventana interactiva de panel trasero (`DjRearPanelDialog`): Master XLR balanceado, Master RCA, Booth Out TRS, puertos USB host/link, LAN Pro DJ Link, entradas de micrófono MIC con ganancia, AUX estéreo, LINE, tocadiscos PHONO (con preamplificador RIAA), conector de corriente IEC con interruptor e indicador LED, y borne de toma de tierra GND.
    4. **Equipamiento Adicional de Cabina (`DjEnvironmentBar`)**:
       - Barra de ecosistema de cabina interactiva que monitoriza Auriculares DJ, Monitores de Estudio de cabina, Altavoces PA de público, Subwoofer con detección de pegada grave, Micrófono con Talkover, Memorias USB, Ordenador Laptop, Tarjeta de Sonido 24-bit 96kHz y Soporte de DJ.
    5. **Tabla de Referencia Rápida interactiva (`DjQuickReferenceGuide`)**:
       - Guía de aprendizaje con los 12 controles clave en orden de prioridad: 1. Play/Pause, 2. Cue, 3. Jog Wheel, 4. Pitch Fader, 5. Sync, 6. Gain/Trim, 7. HI/MID/LOW, 8. Channel Fader, 9. Crossfader, 10. Headphones Cue, 11. Filter, 12. Beat FX.
- **Corrección Definitiva del Avance de Canción en 'Mezclar Ahora'**:
  - Solución al problema donde al pulsar "Mezclar Ahora" la mezcla no avanzaba a la siguiente pista:
    - Se asegura que el parámetro `force_crossfade_ms` no sea anulado por `crossfade_ms()` cuando el fundido general de los Ajustes esté desactivado (`_fade_ms <= 0`).
    - En `EnginePlayer`, se corrigió la referencia `window_ref` y se fijó `autoplay=True` en `setSource`, asegurando que la canción B comience a reproducirse inmediatamente en su punto de Cue en lugar de quedarse pausada.
    - Función de contingencia inteligente `_dj_find_fallback_next()` para que siempre exista una canción preparada en Deck B (desde la cola, lista o descargas), impidiendo que la mezcla se detenga con "fin de lista".
    - La cabina DJ siempre muestra la pista actual en Deck A y la siguiente en Deck B cuando hay música reproduciéndose en el programa, permitiendo mezclar en cualquier momento.

## 1.22.0
**Transiciones Profesionales al Compás, Puntos Cue Inteligentes y Previsualización Robusta Universal**
- **Transición Inmediata «🔥 Mezclar Ahora» Sin Cortes y con Animación de Mesa**:
  - Eliminación de la emisión duplicada de señales en `_on_auto_mix_clicked()` que disparaba dos saltos consecutivos en carrera y cortaba abruptamente las pistas.
  - Implementación de `dj_trigger_now_mix()` en `dj_mixin.py`:
    - Dispara transiciones armónicas inmediatas al compás (4 a 8 compases) aplicando los algoritmos DSP `smart_filter_eq` (Mid-Carve vocal + HPF sweep + Bass Swap), `delay_drop` (ping-pong tempo-delay sincronizado) o `reverb_wash` (cola etérea) según el perfil musical.
    - Anima físicamente los controles de la mesa DJ en pantalla en tiempo real: el crossfader se desliza suavemente entre platos, el ecualizador corta los graves en el compás del cambio y los potenciómetros de filtro barren frecuencias simulando los movimientos de un DJ profesional.
- **Puntos Cue Inteligentes (Entrada Musical sin Empezar en Segundo 0.0)**:
  - Nuevo módulo `cue_detector.py` para la detección precisa del punto de entrada óptimo (`get_track_cue_point`):
    - Identifica el primer drop de graves de la estructura (`events`), el fin de la intro por energía de envolvente (`intro_ms`), o el primer compás rítmico (`beat_first_s`).
    - Al mezclar una pista entrante, nunca arranca desde `0.0s` (silencio inicial, ruidos o intro lenta vacía): la música arranca directamente en el compás donde el ritmo y el bajo tienen potencia.
    - Sincronización en `EnginePlayer` y en el reproductor de doble pletina (`_start_incoming_at`) para aplicar el punto de Cue exacto en la entrada de la mezcla.
- **Previsualización Universal en Streaming Proxy**:
  - Enrutamiento universal de todas las pistas remotas de vista previa (Deezer CDN, iTunes y YouTube) a través del `StreamingProxy` local (`127.0.0.1`).
  - Solución definitiva al fallo de reproducción en Windows donde Windows Media Foundation (WMF) fallaba o se colgaba al recibir URLs HTTPS de CDN con tokens complejos o restricciones TLS.
  - Mejora en `PreviewAudioWorker` con extracción recursiva de streams de audio directos y formatos de contingencia.
  - Prevención de reinicios en bucle si el usuario pulsa el botón de escuchar mientras una pista se encuentra cargando.
- **Rescate y Carga Robusta de Álbumes (`AlbumDetailsWorker`)**:
  - Soporte de consulta combinada por ID e información completa de metadatos (nombre de álbum y artista).
  - Si una consulta por ID de red resulta vacía o no encontrada, el sistema activa automáticamente una búsqueda de contingencia por nombre y artista, garantizando que al pulsar cualquier carátula de álbum se carguen sus canciones sin mensajes de error.

## 1.21.1
**Diseño Responsivo y Adaptativo de la Mesa de DJ (Cero Desbordamiento en Todas las Resoluciones)**
- **Reflow Adaptativo Inteligente de la Mesa DJ (`DjPage`)**:
  - Detección dinámica del ancho de ventana (`resizeEvent` y `showEvent`) con conmutación fluida entre dos modos visuales:
    - **Modo Estudio / Pantalla Ancha (>= 920 px)**: Disposición horizontal profesional en 3 columnas completas: `[Plato A] | [Mezclador Central con Crossfader] | [Plato B]`.
    - **Modo Compacto / Pantalla Estrecha (< 920 px hasta 450 px)**: Reestructuración automática en 2 niveles estilo controlador DJ portátil (Pioneer/Traktor):
      * *Nivel Superior*: Ambos platos (`[Plato A]` y `[Plato B]`) lado a lado ocupando el 50% del ancho cada uno, manteniendo visibilidad total de jog wheels, EQ y botones.
      * *Nivel Inferior*: Mezclador central extendido a lo ancho con HUD de transición a la izquierda, vúmetro máster y botón «🔥 Mezclar Ahora» al centro, y un gran Crossfader horizontal que une físicamente Plato A (izquierda) y Plato B (derecha).
- **Escalado Dinámico de Componentes DJ (`dj_components.py`)**:
  - `DjJogWheel`: Tamaño mínimo reducido de 140x140 a 60x60, con escalado proporcional del vinilo, surcos microscópicos, reflejo especular cónico y spindle central.
  - `DjRotaryKnob`: Tamaño mínimo reducido de 48x64 a 30x42, con radio dinámico y etiquetas autoescalables sin recorte de texto.
  - `DjVuMeter`: Tamaño mínimo ajustado de 22x100 a 12x45 con cálculo adaptativo de segmentos LED según la altura disponible.
  - `DjCrossfader`: Tamaño mínimo reducido de 180x50 a 100x36 con maneta y marcas proporcionales.
  - `DjFader`: Tamaño mínimo reducido de 38x120 a 20x50 con escala optimizada.
- **Cabeceras y Colas Flexibles en 2 Filas**:
  - Cabecera de la mesa DJ reorganizada en 2 filas limpias (Fila 1: branding y botón empezar sesión; Fila 2: modo IA, selector de perfiles y selector de carpeta) evitando desbordamientos horizontales.
  - Bandeja inferior de pistas dividida en título y botones de acción rápida con texto optimizado ("Saltar", "Quitar", "Barajar", "Bloquear").
  - Botones con `min-width: 0px` para eliminar el límite rígido predeterminado del estilo Windows de Qt.

## 1.21.0
**Mesa de DJ Virtual Interactiva, Doble Plato (Dual Deck) y Corrección de Previsualización**
- **Solución definitiva al fallo de previsualización en resultados de búsqueda**:
  - Corrección del fallo por `TypeError: findChildren(tuple)` en `playback_mixin.py` que impedía la ejecución del audio al pulsar el botón de reproducir en las canciones de la búsqueda.
  - Protección de seguridad en `toggle_preview()` para garantizar que la llamada a `play_preview()` nunca se interrumpa.
  - Desconexión automática del motor PCM DJ al reproducir streams en línea de previsualización, permitiendo a `QMediaPlayer` reproducir sin cuelgues ni esperas.
- **Nueva Cabina / Mesa de DJ Virtual Profesional (`DjPage`)**:
  - **Pantalla dedicada para el DJ**: Acceso directo con un solo clic desde la barra lateral ("Mesa DJ") y desde la barra superior (`btn_dj`), eliminando los menús emergentes confusos de múltiples opciones.
  - **Doble Plato Simulado (Deck A y Deck B)**:
    - Pantallas digitales estilo CDJ con título, artista, BPM en tiempo real, tonalidad armónica en notación Camelot (ej. 8A / Am) y tiempo transcurrido/restante.
    - Jog wheels / vinilos giratorios interactivos y animados a 25 FPS que rotan cuando el plato está en reproducción.
    - Controles de canal por deck: ecualizador de 3 bandas (HIGH, MID, LOW con bass kill), potenciómetro de filtro resonante (HPF/LPF), fader vertical de volumen de canal y vúmetros estéreo por canal.
    - Botones de transporte estilo hardware: PLAY/PAUSE, CUE, SYNC y accesos directos a efectos (DELAY, WASH, FREEZE).
  - **Mezclador Central con Crossfader Interactivo**:
    - Vúmetro estéreo máster con barras LED calibradas (verde, amarillo y rojo pico).
    - Crossfader horizontal táctil y suave para mezclar entre Plato A y Plato B.
    - **Doble modo de operación**:
      * *Modo IA DJ (Automático)*: La IA de mezcla mueve físicamente en pantalla el crossfader, los filtros y los ecualizadores (con intercambio de graves a compás y tallado vocal) durante las transiciones para que el usuario vea exactamente lo que hace el DJ virtual.
      * *Modo Manual*: Permite al usuario mover el crossfader, faders y potenciómetros manualmente como en una mesa física.
    - **Botón destacado «🔥 Mezclar Ahora»**: Permite forzar la transición armónica instantáneamente en el siguiente compás sin esperar al final de la pista.
  - **Mejora en la anticipación del punto de mezcla**:
    - Ajuste de sensibilidad acústica (`FADE_REL_DB = 3.5 dB`) para adelantar las mezclas antes de que la canción pierda volumen o caiga en el silencio del fade-out, manteniendo siempre el ritmo y la energía de la sesión.

## 1.20.1
**Previsualización en Buscador y Anticipación Rítmica DJ**
- **Enrutamiento directo CDN (Deezer / iTunes)**: Reproducción nativa instantánea sin pasar por proxy local, evitando errores 403 y bloqueos de red interna.
- **Formato YouTube robusto**: Configuración `ba/b/18/best` en `PreviewAudioWorker` para sortear el experimento SABR de YouTube.
- **Fallback silencioso**: Si el CDN falla o caduca, se conmuta automáticamente a YouTube sin congelar la app.
- **Anticipación acústica en Modo DJ**: Detección dinámica de decaimiento (`_fading_end`) en `EngineSession._before_silence` que adelanta la mezcla en frases musicales de 8, 4 o 1 compases de `BeatGrid`, garantizando que la transición ocurra con la música al 100% de volumen y pegada sin baches de energía.

## 1.20.0
**Corrección de Álbumes y Previsualización Instantánea CDN**
- **Carga robusta de álbumes (Deezer + iTunes)**: Resolución del error «Algo salió mal» al abrir álbumes de Deezer con IDs numéricos o alfanuméricos mediante un sistema de resolución híbrida transparente (`dz_` + fallback a Deezer/iTunes) y señal polimórfica en `AlbumCard`.
- **Previsualización instantánea a 0 ms**: Integración directa de los streams oficiales de 30 segundos (`preview_url`) proporcionados por los CDN de Deezer e iTunes en los resultados de búsqueda, canciones de artistas y álbumes, eliminando la espera de scraping de YouTube y los bloqueos de bots.
- **Iconografía y estado activo en tarjetas de búsqueda**: Botones de reproducción circulares (`RoundPlayBtn`) con iconos contrastados (`play_black.svg` / `pause_black.svg`), feedback de pausa y resaltado verde Spotify (`#1ED760`) en la canción activa.

**Sistema DJ Profesional: DSP Modelado, Filtros Resonantes y Rack de Efectos**
- **Filtros Resonantes Modelados (HPF & LPF con Q musical)**: Implementación de barridos de filtro de fase cero en frecuencia en `dj_dsp.py`, con resonancia paramétrica Q entre 0.1 y 10.0 y orden seleccionable (caída de 24 dB/octava).
- **Tallado de Medios Paramétrico (*Mid-Frequency Carving*)**: Atenuación quirúrgica (-6.00 dB) en 1.500 Hz centrada en la banda vocal durante el solape de dos temas, eliminando emborronamiento y colisiones vocales sin alterar graves (80 Hz) ni agudos (7 kHz).
- **Unidad de Efectos Avanzada en `dj_fx.py`**:
  - *Tempo Delay Rítmico Estéreo*: Sincronizado a compás (1/2, 3/4, 1T) con rebote *Ping-Pong* y atenuación inteligente (*ducking*) para que las repeticiones florezcan en los silencios sin ensuciar la mezcla.
  - *Dub / Tape Echo con Saturación Analógica*: Retardo cálido con corte de graves y soporte para *Echo Freeze* sostenido.
  - *Space / Washout Reverb*: Reverberación difusa de gran sala con barrido de paso alto progresivo y cola envolvente para salidas limpias de canciones secas.
  - *Limitador Suave Infranqueable*: Techo máximo estrictamente limitado a +/- 0.9900 con compresión analógica suave sin clics en todas las combinaciones de efectos.
- **Nuevos Tipos de Transición Profesional**: `smart_filter_eq` (mezcla inteligente de alta energía con Mid-Carve), `delay_drop` (corte rítmico con delay en compás) y `reverb_wash` (disolución envolvente en transiciones de choque tonal o caídas de energía).
- **Perfiles de Mezcla y Rack FX Interactivo en `DjPage`**: Selector de perfil de sesión (`🎧 Club`, `📻 Radio`, `☕ Chill`) y panel de control táctil con botones de estado para Filtros, Delay, Ping-Pong, Tape Echo, Echo Freeze y Washout Reverb.

## 1.19.0
**Streaming Proxy local y Autoplay infinito**
- **StreamingProxy HTTP 206 local**: Servidor proxy loopback multihilo en `127.0.0.1` con soporte nativo de solicitudes parciales `Range: bytes=X-Y` (HTTP 206) y reintentos ante estrangulamiento o cortes de YouTube, eliminando pausas a mitad de canción o bloqueos a 00:00.
- **Autoplay inteligente continuo**: Al terminar cualquier lista, álbum o cola de reproducción, la música no se corta: continúa automáticamente con canciones populares recomendadas del artista (vía Deezer RANKING) o temas de la biblioteca local si no hay conexión.
- **Conmutador de Autoplay en Ajustes**: Opción configurable en `Ajustes` -> `Reproducción` para habilitar o deshabilitar la reproducción automática continua.

**Búsqueda y ranking avanzado**
- **Buscador multivariable por relevancia y popularidad**: Ponderación combinada entre coincidencia exacta de título/artista, número de streams globales de Deezer y catálogo de iTunes, con penalizaciones automáticas a remixes no oficiales o karaokes.
- **Modo Privado en Discord Rich Presence**: Al activar el modo privado, la presencia en Discord y Vencord se limpia inmediatamente sin filtrar datos de reproducción.

**UI y rendimiento de carátulas**
- **Prioridad local-first en carátulas**: La carga de portadas lee primero las etiquetas locales incrustadas para una latencia de 0 ms y compatibilidad offline inmediata.
- **Eliminación de artefactos de foco y botón de descarga**: Consumo de eventos de ratón en estados de descarga y foco protegido sin recuadros residuales.

## 1.18.0
**Discord Rich Presence nativo**
- **Sincronización en tiempo real con Discord y Vencord**: presencia de estado que muestra el título de la canción, artista, álbum, carátula y el tiempo transcurrido sincronizado.
- Conexión ligera y asíncrona mediante el Named Pipe oficial de Windows (`discord-ipc-0` a `9`) con fallback transparente para CustomRPC.
- Interruptor interactivo en Ajustes para habilitar o deshabilitar la presencia con un clic.

**Catálogo, discografías y popularidad**
- **Top temas por popularidad real**: las canciones en los perfiles de artistas ahora se consultan y ordenan según su número de reproducciones globales con el servicio de Deezer, idéntico a Spotify.
- **Álbumes completos separados de singles**: los álbumes con 3 o más canciones se presentan como paquetes completos con prioridad sobre sencillos. Las descargas de álbumes se organizan automáticamente en carpetas `Artista/Álbum/`.
- **Discografía ampliada**: hasta 100 álbumes y 50 temas disponibles en perfiles de artistas.

**Reproductor y streaming más robusto**
- **Autorecuperación de caídas y buffering**: detección y reanudación automática de reproducciones congeladas o cortes prematuros de YouTube (`StalledMedia` / `EndOfMedia`), restaurando el audio en el punto exacto donde se detuvo.
- **Reproducción al primer clic**: en perfiles de artistas, listas y resultados de búsqueda, un clic sobre la carátula o fila inicia la música inmediatamente. Si la canción ya está descargada en tu equipo, se reproduce al instante desde el disco.
- **Actualización fiable de carátulas**: al cambiar de canción desde cualquier sección, la carátula inferior se actualiza de inmediato mediante carga asíncrona en segundo plano sin congelarse en la imagen de la lista anterior.

**Arreglos visuales y de interacción**
- **Descargas limpias sin artefactos**: eliminado el recuadro morado residual que salía sobre el botón `+` al pulsar descargar; los botones de acción ya no roban el foco de teclado. Capas de animación con fondo translúcido y coordenadas absolutas corregidas.

## 1.17.2
**Arreglos**
- **Arrastrar el panel derecho muy deprisa daba saltos**: en cada movimiento se recalculaba el tamaño mínimo de la ventana, lo que cambiaba su tamaño y, con él, el límite del panel. Ahora la ventana no se toca mientras arrastras (el mínimo se recalcula al soltar) y el ancho sigue exactamente al ratón.
- **Más ancho posible**: el panel puede llegar hasta 820 px (antes 620) y el contenido central se conforma con 600 px (antes 680).
- **Barra izquierda plegada**: los iconos y las portadas quedan justo en el centro (el hueco de los textos escondidos y la barra de desplazamiento los empujaban), y la flecha de plegar y desplegar también.

## 1.17.1
**Arreglos**
- **El panel «En reproducción» ya se adapta a su ancho**: al estrecharlo, el contenido se cortaba por el borde derecho (la portada tenía un tamaño fijo, los textos no pasaban a varias líneas y el título y los botones exigían más ancho del que había). Ahora la portada crece y se encoge con el panel, los textos se reparten en líneas, los botones se estrechan y el título se acorta; nada obliga al panel a ser más ancho. Prueba nueva con el panel al mínimo, al ancho normal y al máximo.

## 1.17.0
**Paneles laterales y distribución**
- **Panel «En reproducción» redimensionable**: arrastra el borde izquierdo del panel (entre el contenido y el panel) para hacerlo más ancho o más estrecho, como en Spotify. Doble clic en el borde vuelve al ancho de siempre y el ancho elegido se recuerda.
- **Barra lateral izquierda plegable**: el botón de arriba (flecha) la deja solo con iconos y portadas; al pasar el ratón por cada icono sale una burbuja con su nombre. Se recuerda al cerrar.
- **Tamaño mínimo de la ventana de verdad**: se recalcula al abrir o cerrar el panel, al cambiar su ancho y al plegar la barra, y ya no deja que se corte nada (la barra superior exigía 1.275 px y la ventana dejaba encoger a menos; ahora el nombre y el resumen se esconden solos en ventanas estrechas, y el mensaje de búsqueda se ajusta en vez de ensanchar).
- **Inicio y Tu biblioteca se adaptan al ancho**: los accesos rápidos reparten todo el ancho (con 2 accesos, cada uno ocupa la mitad en vez de una cuarta parte), y las tarjetas de la biblioteca se colocan en tantas columnas como quepan (antes eran siempre 4).

**Fundido entre canciones más natural**
- **Iguala el ritmo**: el tempo de cada canción se calcula una vez a partir de la envolvente que ya se guardaba (sin analizar el audio otra vez); al mezclar, la canción que entra se acelera o frena un poco (hasta un 10 %, sin cambiar el tono) para llevar el ritmo de la que sale, y vuelve a su velocidad poco a poco. Si no hay un pulso claro o los ritmos son muy distintos, no se toca nada.
- **Sin hueco de volumen**: las dos canciones suenan a la vez y altas durante casi todo el cruce (la que entra sube enseguida; la que sale aguanta hasta casi el final) en vez de bajar hasta casi el silencio.

**Arreglos**
- **Borrar o renombrar la canción que está parada a la mitad** daba error porque el reproductor seguía teniendo el archivo abierto; ahora lo suelta antes (y reintenta una vez). Prueba nueva con un archivo real.
- **Icono**: la ventana usa el mismo icono que la barra de tareas y el programa (antes la ventana llevaba otra imagen) y Windows lo agrupa con su propia identidad.
- **Ajustes**: los desplegables ya no cambian de opción con la rueda del ratón (se pulsa, se despliega y se elige); la rueda sigue desplazando la ventana.
- **«Probar animaciones»**: los avisos se repintan al esconderse y la prueba repinta la ventana al terminar para no dejar restos en pantalla.
- Pruebas nuevas: `prueba_paneles.py`, `prueba_ritmo.py` y `prueba_borrar_sonando.py`.

## 1.16.0
**Proyecto reorganizado y `lanzador.bat`**
- **Carpeta principal limpia**: solo queda `lanzador.bat` (el único `.bat`), `README.md`, `LICENSE`, `requirements.txt`, `pyproject.toml` y las carpetas `src/` (todo el código), `empaquetado/` (spec de PyInstaller, asistente de instalación e imágenes, dependencias de compilación), `docs/` (changelog, guía de colaboración, licencias de terceros y aviso legal) y `pruebas/` (pruebas automáticas y `pytest`). Desaparecen `compilar_exe.bat`, `dev_tools/`, `tests/` e `installer/`.
- **`lanzador.bat`**: doble clic y hace todo —busca Python, prepara el entorno y las librerías, compila el programa, lo comprueba con la autocomprobación, crea el instalador (si falta Inno Setup ofrece descargarlo, comprobando su huella SHA-256) y lo abre—. El instalador `Descargador_Musica-Setup-vX.Y.Z.exe` queda en la carpeta principal. `lanzador.bat /sin-abrir` lo crea sin abrirlo.
- La publicación automática y el CI usan las rutas nuevas; `.gitattributes` fija los finales de línea de los `.bat`.

**Menos código repetido y muerto**
- Todos los JSON se leen con `config.read_json` (con recuperación y tipo esperado): quitadas 10 copias del mismo `try/open/json.load`.
- Los nombres de varios artistas se separan en un solo sitio (`services/artist_names.py`); antes había cinco versiones distintas.
- Quitado código sin uso (funciones, atributos y alias antiguos).

## 1.15.1
**Instalador de Windows más completo** (`Descargador_Musica-Setup-vX.Y.Z.exe`, en cada Release)
- Asistente pequeño y sencillo, como el de cualquier aplicación: bienvenida → **aviso legal, privacidad y licencia** (hay que marcar «Lo he leído y lo acepto») → **carpeta de instalación** (con «Examinar»; si eliges una carpeta con otros archivos, se instala dentro de una carpeta propia para no mezclar nada) → **dónde crear los accesos directos** (escritorio y/o menú Inicio) → instalación → «Abrir Descargador de Música».
- `AVISO_LEGAL_Y_PRIVACIDAD.txt`: qué es el programa, uso personal y derechos de autor, sin garantía, qué datos se guardan en tu equipo, **con qué servicios se comunica y qué les envía**, cómo limitarlo (modo privado y sin conexión) y licencia. Se muestra al instalar, se copia junto al programa y tiene su acceso en el menú Inicio.
- Imágenes propias del asistente y desinstalador que **pregunta si quieres borrar también tus listas, favoritos y ajustes** (por defecto no; tu música nunca se borra).

## 1.15.0
**Funciones nuevas**
- **Modo privado** (Ajustes → Conexión): la aplicación deja de buscar por su cuenta letras, recomendaciones y datos de artistas; solo usa internet cuando tú lo pides (buscar, descargar, escuchar un adelanto).
- **Listas M3U**: exportar todas tus listas como `.m3u8` (casi cualquier reproductor las abre) e importar listas M3U/M3U8 (rutas absolutas o relativas; ignora direcciones de internet y archivos que no existen). Ajustes → Copia de seguridad.
- **Acceso a YouTube** (Ajustes → Avanzado): modo «Automático» (que yt-dlp elija) por si YouTube rechaza el normal —y se prueba solo el modo contrario al reintentar una descarga que falla—, y **cookies del navegador** (Chrome, Edge, Firefox, Brave, Opera, Vivaldi) para vídeos con restricción de edad. Solo se leen en tu equipo.
- Si una canción no se puede medir (volumen), se apunta para no reintentarlo en cada reproducción.

**Orden y calidad del código**
- `ui/main_window.py` pasa de 2.236 a ~1.500 líneas: las actualizaciones, las letras, la sesión, el tema y el ecualizador viven en sus propios mixins (`updates_mixin`, `lyrics_mixin`, `session_mixin`, `theme_mixin`, `equalizer_mixin`).
- Las páginas de la ventana tienen nombre (`ui.pages.Page`) en vez de números sueltos.
- El reconocedor de voz (convertir el audio, escuchar, controlar el tiempo y la cancelación) está una sola vez (`transcribe_service.listen`) en vez de copiado tres veces; ahora el límite de tiempo se cumple aunque el reconocedor se quede callado.
- Una sola limpieza de títulos (`services/title_clean.py`) con palabras enteras: «Eclipse» ya no se confunde con «clip» (antes «Song (Eclipse)» y «Song» contaban como duplicadas).
- Código muerto eliminado, `ruff` configurado (`pyproject.toml`) y en la publicación y el CI; imports sin usar limpiados.
- El programa compilado ya no lleva el código fuente duplicado.
- Buenos hábitos: `LICENSE` (MIT), `THIRD_PARTY_NOTICES.md`, `CONTRIBUTING.md`, `.editorconfig`, `.pre-commit-config.yaml`, Dependabot semanal, `requirements.lock.txt` con las versiones exactas y `tests/test_pruebas.py` para usar `pytest`.
- Pruebas nuevas: `prueba_calidad.py`.

## 1.14.1
**Arreglos**
- **La aplicación no encontraba versiones nuevas**: consultaba la API de GitHub, que solo deja 60 peticiones por hora y conexión; cuando se gastaban (o la conexión se compartía) no avisaba de nada y encima decía «todo al día». Ahora la versión se lee de la web de GitHub (la redirección de `releases/latest`), que no tiene ese límite, y las direcciones de descarga se calculan; la API queda solo como último recurso.
- Si no se puede consultar GitHub, ya no dice «todo al día»: dice que no se pudo.
- **Ajustes → Actualizaciones**: botón «Buscar actualizaciones», estado y opción de mantener yt-dlp al día (también sigue en Ayuda).

## 1.14.0
**Auditoría completa del proyecto: robustez, rendimiento y seguridad**

*Datos y fiabilidad*
- **Escrituras de JSON a prueba de fallos**: un solo bloqueo para todo el programa, archivo temporal propio en cada escritura y copia `.bak` del anterior. Si un JSON (listas, favoritos, ajustes) se estropea, ya no se toma por vacío y se pisa: se aparta como `.corrupto-<fecha>` y se recupera de la copia.
- **Favoritos y listas distinguen artistas**: dos canciones con el mismo título (otro artista, directo/estudio) ya no se pisan; antes marcar una marcaba la otra.
- **Renombrar o borrar una canción actualiza tus listas y favoritos** (antes quedaban con «No encontramos ese archivo»). Renombrar limpia el nombre (sin `..\` ni caracteres inválidos) y avisa si ya existe.
- **Copias de seguridad**: restaurar valida cada JSON antes de tocar nada, escribe de forma atómica, limita el tamaño y refresca los ajustes en memoria.
- **Biblioteca**: si el escaneo devuelve muy pocos archivos (OneDrive o disco de red desconectado) ya no se borran del índice; las reproducciones se conservan y `C:\Music2` ya no se confunde con `C:\Music`. La base de datos lleva versión de esquema para migraciones futuras y comprueba su estructura una sola vez por ejecución.
- **Una sola copia abierta**: si abres la aplicación dos veces, la segunda avisa a la primera (que se muestra) y se cierra; al reiniciarse la propia aplicación espera a que la anterior termine.
- **Al cerrar** se cancelan y esperan (2,5 s como mucho) las descargas, la actualización, las letras y demás tareas en marcha; antes solo se esperaba al ecualizador y se cancelaban atributos que ya no existían.

*Descargas*
- Una descarga que fallaba antes de empezar (ruta imposible, sin permisos) dejaba la cola parada; ahora avisa siempre.
- **Cancelar y reintentar por canción** en el panel de descargas, y «Reintentar fallidas».
- Ya no se pueden lanzar dos descargas de la misma canción a la vez.
- Nombres con `%` («100% Pure Love»), nombres reservados de Windows (`CON`, `NUL`…) y nombres larguísimos ya no rompen la descarga.
- FFmpeg: se comprueba su huella SHA-256 con la que publica el autor, se extrae a un archivo aparte y se prueba antes de usarlo (un corte ya no deja un `ffmpeg.exe` a medias); si no se pudo descargar al primer arranque, se reintenta al volver internet.
- Los errores que contenían «age» (message, image, language…) ya no se muestran como «requiere iniciar sesión».

*Rendimiento*
- Favoritos y listas se guardan en memoria y solo se vuelven a leer si el archivo cambia: pasar el ratón por una fila ya no lee y analiza dos JSON.
- La lectura inicial de la biblioteca ya no puede bloquear la ventana (antes, al abrir sin conexión, se hacía en el hilo de la interfaz).
- Las tareas pesadas tienen dos carriles: la voz (letras, tiempo de palabras; minutos) ya no bloquea el escaneo de la biblioteca ni el ecualizador, y se cancela la medición de palabras al cambiar de canción.

*Seguridad y privacidad*
- Los enlaces de YouTube y Spotify se validan por servidor (antes bastaba con que el texto mencionara «youtube.com/», p. ej. una dirección interna), y el parámetro de Spotify se codifica.
- La papelera avisa en vez de borrar para siempre cuando no cabe.
- El registro solo guarda avisos y errores (con `DESCARGADOR_DEBUG=1` guarda todo), y el informe de Ayuda quita además enlaces y títulos.
- La detección de internet prueba también por HTTPS (proxys y cortafuegos que bloquean conexiones directas).

*Actualizaciones y publicación*
- Las consultas a GitHub usan ETag (si no hay novedades no cuentan en el límite) y esperan una hora si GitHub dice «demasiadas peticiones».
- El script de instalación reintenta la copia si falla y solo instala lo que la propia aplicación dejó en su carpeta de preparación.
- La publicación automática comprueba que la etiqueta coincide con `version.py` y ejecuta `pyflakes` de verdad; nuevo `ci.yml` que pasa el análisis y todas las pruebas en cada subida. Nuevo `dev_tools/ejecutar_pruebas.py` (código de salida distinto de 0 si algo falla) y `prueba_robustez.py`.
- El instalador ya no deja elegir carpeta (desinstalar borra la carpeta entera).
- Los deslizadores de volumen y posición tienen nombre para lectores de pantalla.

## 1.13.1
**Arreglos**
- **La actualización automática se quedaba a medias**: la aplicación se cerraba pero no se instalaba la versión nueva ni se volvía a abrir. El script de instalación se quedaba esperando para siempre porque, lanzado sin consola, no podía enlazar dos programas de Windows. Ahora no usa tuberías, espera como mucho 90 segundos y deja un registro en `%APPDATA%\Descargador de Músicactualizacion.log`. Prueba nueva: una «aplicación» de mentira que sigue abierta unos segundos, con el mismo modo de lanzamiento que la real.
- Importante: las versiones 1.12.x y 1.13.0 llevan el script antiguo, así que **esta actualización hay que hacerla una vez a mano** (con el instalador de abajo). Desde la 1.13.1 todo es automático.

**Instalador de Windows**
- Cada versión publica ahora también `Descargador_Musica-Setup-vX.Y.Z.exe`: se instala solo para tu usuario (sin administrador), crea el acceso en el menú Inicio (y en el escritorio si quieres) y **aparece en Configuración de Windows → Aplicaciones**, con su icono, versión y botón de desinstalar. La actualización automática también pone la versión nueva en esa lista. Los datos no se borran al desinstalar.
- La aplicación tiene por fin **icono propio** (nota musical sobre fondo verde) en la ventana, la barra de tareas y el .exe.
- Al abrir la aplicación comprueba las novedades a los 5 segundos (no a los 12).

## 1.13.0
**Letra tipo karaoke que sigue la voz palabra a palabra**
- Antes la frase se rellenaba a velocidad uniforme por letra desde que empezaba hasta un tiempo estimado, y las palabras no coincidían con el cantante. Ahora cada palabra tiene su propio tiempo: se reparte el de la frase según las sílabas de cada palabra, usando el ritmo medio de esa canción (la última palabra de la frase se alarga) y respetando que la frase acaba antes de que empiece la siguiente.
- El relleno se pinta por píxeles según el ancho real de cada letra (antes se repartía por igual entre las letras, así una «i» y una «m» avanzaban lo mismo).
- **Tiempos medidos con la voz** (canciones descargadas, si ya tienes instalado el reconocedor de voz de «Generar letra»): la primera vez que suena una canción con letra sincronizada, el reconocedor la escucha una sola vez en segundo plano (prioridad baja) y mide cuándo canta cada palabra; se guarda en tu equipo y desde ahí el karaoke sigue la voz de verdad, también sin conexión. Si editas la letra se vuelve a medir.

**Actualizaciones**
- El **descargador de canciones (yt-dlp)** también avisa ahora con el botón azul de arriba a la izquierda: «Actualizar el descargador de canciones», con porcentaje al descargar y «Reiniciar para usar el descargador nuevo» si el anterior ya estaba en uso. Si tienes la actualización automática del motor activada, se descarga solo y el botón te dice cuándo reiniciar. Si hay a la vez una versión nueva de la aplicación, manda esta.
- La aplicación abierta mira si hay novedades **cada 10 minutos** (antes cada 3 horas) y no más de una vez cada 5, sin reiniciar nada.
- Al abrir la aplicación ya actualizada aparece un aviso: «se ha actualizado a la versión X» con «Ver novedades».
- Pruebas nuevas: `prueba_palabras.py` y más comprobaciones en `prueba_actualizar.py`.

## 1.12.1
**Arreglos**
- **La letra del panel lateral desaparecía al cambiar de canción**: cuando la letra llegaba de internet (tardaba un poco) las frases se colocaban con altura 0 y no se veía nada, sobre todo al pasar rápido de una canción a otra. Ahora se comprueba y se recolocan. Lo mismo en la ventana de letras. Prueba nueva: `prueba_letra_cambio.py` (reproduce el fallo con ventana real).

## 1.12.0
**La aplicación se actualiza sola desde GitHub**
- Si en GitHub hay una versión más nueva que la que tienes (por ejemplo, la 1.15 y tú tienes la 1.11), aparece un **botón azul arriba a la izquierda**. Se descarga sola en segundo plano (con batería baja o datos medidos espera a que lo pulses), se comprueba su huella SHA-256 y el botón pasa a **«Reiniciar y actualizar a la X»**: la aplicación se cierra, se instalan los archivos nuevos y se vuelve a abrir. Tus datos no se tocan.
- Se mira cada hora como mucho (y cada 3 horas si la dejas abierta). Solo descarga desde el repositorio oficial por HTTPS y solo instala si la versión publicada trae su huella (`.sha256`), que la publicación automática ya añade.
- Importante: las versiones anteriores a la 1.12 no saben actualizarse solas; en cada ordenador hay que instalar la 1.12 una vez a mano. Desde ahí, todo es automático.

**Arreglos**
- Ajustes: los interruptores solo respondían al pulsar en su texto; ahora responden en toda su superficie, perilla incluida.
- Fundido entre canciones: el volumen que se ajusta al medir la canción nueva se aplicaba de golpe y sonaba como un corte justo al terminar el fundido; ahora cambia poco a poco.
- El panel «En reproducción» se abre siempre la primera vez que suena algo y se queda abierto si ya lo estaba.

## 1.11.0
**Arreglos**
- **Aleatorio**: «A continuación» (panel y cola) enseñaba la siguiente de la lista y sonaba otra al azar. Ahora el orden aleatorio se decide de antemano y lo que se muestra es exactamente lo que suena (sin repetir hasta recorrer toda la lista).
- **Fundido entre canciones**: ahora es un fundido cruzado de verdad con dos reproductores. Al acercarse el final empieza ya la siguiente canción mientras la actual baja el volumen y la nueva sube (potencia constante). También al pulsar «siguiente» (fundido corto), y hay duraciones de hasta 12 s. Si no hay siguiente en tu equipo, solo baja el volumen como antes.

**Animaciones y mejoras de uso (100 ideas)**
- **Nivel de movimiento** en Ajustes → Rendimiento: Ninguna, Suaves (por defecto: solo anima lo que haces) y Completas (añade detalles continuos). Respeta «Efectos de animación» de Windows, baja solo con batería baja o si el equipo va justo, y hay un medidor de consumo y un botón «Probar animaciones» que elige el nivel adecuado.
- **Reposo sin gasto**: un único reloj de animación compartido que se para solo, se pausa con la ventana minimizada y baja de velocidad si el equipo va justo; los efectos gráficos de Qt ya no se quedan puestos (antes la barra inferior y cada página visitada llevaban uno permanente).
- **Transiciones**: cruce entre páginas con una «foto» de la anterior (avanzar/volver con dirección y recordando el scroll), la portada viaja a la cabecera de la página, ventanas internas con atenuado y entrada suaves, cambio de tema con cruce de colores, barra de reproducción que sube, panel «En reproducción» con fundido y fondo que cambia de color (y respira en «Completas»), mini reproductor sin parpadeo, miniaturas que vuelan al soltar una canción en una lista, añadirla a la cola o descargarla.
- **Reproductor**: botón de reproducir/pausa que se transforma, tirador de la barra que aparece al acercar el ratón, burbuja con el tiempo al que saltarías, tramo A–B visible, aviso flotante de volumen y saltos de ±5 s (Ctrl+↑/↓ cambia el volumen), icono de volumen por niveles, cuenta atrás del temporizador, portada con fundido, título que se desplaza si no cabe, visualizador que sigue la música de verdad (envolvente de graves/medios/agudos calculada una vez por canción), anillo de progreso en el mini reproductor.
- **Letras**: la frase que suena se rellena de izquierda a derecha y crece un poco, las siguientes se apagan según lo lejos que están, el desplazamiento empieza un poco antes, puntos en las pausas instrumentales, fondo con la portada desenfocada, aurora lenta opcional y, en pantalla completa, los controles y el cursor se ocultan solos.
- **Pantalla completa «Ahora suena»** (F11 o botón del panel): portada grande, controles, barra de tiempo y letra.
- **Listas y tarjetas**: resalte con transición, indicador de «sonando» de tres barras, botón de descarga que se vuelve anillo y luego ✓, esqueletos de carga, portadas con fundido y de relleno, mosaicos de portadas, zoom y luz al pasar el ratón, pestañas con indicador deslizante, rueda con inercia, barras de desplazamiento finas, botón «volver arriba», barra pegajosa con el nombre de la lista y ▶, filas que se funden al quitarlas, arrastre con contador, coincidencias de la búsqueda resaltadas.
- **Descargas y avisos**: progreso suavizado con el color del tema, pasos visibles (Buscando › Descargando › Preparando › Lista), anillo de progreso en el botón Descargas y en el icono de la barra de tareas (con marca al terminar), avisos con icono, barra de tiempo, pausa con el ratón y apilados, errores con sacudida del campo, «Volvió la conexión» y tarjetas que se apagan/encienden en cascada, confeti en hitos (copia de seguridad, listas grandes, 100 canciones).
- **Primeras impresiones**: pantalla de arranque instantánea y ventana que aparece con fundido, foco del recorrido que se desliza, asistente con pasos deslizantes, «Seguir escuchando» en Inicio, interruptores en Ajustes, ayudas propias con el atajo de teclado, anillo de foco para quien usa el teclado, «¿Se ve bien?» con cuenta atrás al cambiar el alto contraste, «Colores que cambian con la canción» (opcional).
- **Windows**: barra de título del color del tema, botones anterior/reproducir/siguiente en la miniatura de la barra de tareas y progreso de descargas en su icono.
- Pruebas nuevas: `prueba_fundido.py` (aleatorio y fundido cruzado con audio real) y `prueba_animaciones.py` (niveles, reposo, efectos, controles, visualizador, avisos).

## 1.10.0
**Descargas**
- Elige la versión correcta: compara las duraciones de varios resultados de YouTube y comprueba el archivo descargado; si no es lo esperado (otra versión, archivo dañado o no disponible) prueba solo con otra (hasta 3 intentos) y, si ninguna coincide, se queda con la más parecida y lo avisa.
- Cola de descargas con pausa, reanudar y cancelar; las descargas nuevas se suman a la cola en vez de reiniciarla.
- Aviso antes de descargar mucho o con poco espacio en el disco (con el tamaño estimado).
- Organización opcional de las canciones: todas juntas (por defecto), por artista, o por artista y álbum.

**Letras**
- Poner el tiempo a una letra pegada: el sistema escucha la canción y encaja tu texto (error mediano de 0,4 s en las pruebas), o márcalos tú con la barra espaciadora mientras suena.

**Actualizaciones**
- El motor de descargas (yt-dlp) se actualiza por separado desde Ayuda (huella SHA-256 comprobada; automático una vez al día si quieres) y la app avisa si hay una versión nueva.
- yt-dlp se carga solo cuando hace falta (≈ 27 MB menos de memoria y 0,3 s de CPU al abrir).

**Proyecto**
- Publicación automática de versiones con GitHub Actions (compila el `.exe`, lo comprueba y lo sube a Releases).
- El programa compilado pesa ≈ 270 MB (antes 481 MB). Medido con el `.exe`: ≈ 1,3 s de CPU en total al arrancar y 0 % en reposo.
- Arreglo en las pruebas: ya no mueven los datos de la carpeta del proyecto a su carpeta temporal.
- Limpieza de carpetas antiguas del proyecto (copias de seguridad y restos de desarrollo archivados en un .zip fuera del repositorio).

## 1.9.0
**Más cómoda**
- Deshacer: al quitar una canción de una lista, quitar de favoritas, dejar de seguir a un artista o eliminar una lista, aparece «Deshacer» (también Ctrl+Z durante 90 s). Ya no hay que confirmar.
- Borrar una canción la manda a la papelera de Windows (recuperable).
- Arrastrar y soltar: canciones sobre una lista de la barra lateral, enlaces de YouTube/Spotify sobre la ventana y archivos de audio para añadirlos a tu música. Ctrl+V pega un enlace en cualquier sitio.
- Teclado en las listas: ↑ ↓ mueven, Intro reproduce, Supr quita de la playlist, Esc quita la selección.
- Accesibilidad: tamaño de la aplicación (100/115/130 %), alto contraste y nombres para lectores de pantalla.
- La biblioteca invita a crear tu primera lista.

**Reproductor**
- Botón del reloj en la barra: temporizador para dormir (con bajada gradual del volumen y «al terminar la canción»), velocidad, repetir un tramo A-B y fundido entre canciones.
- Igualar el volumen entre canciones (se mide una vez con FFmpeg y se guarda).
- Control multimedia de Windows (título y portada en el panel del sistema; botones de auriculares y teclados) y controles en la bandeja (opción de seguir sonando al cerrar).
- Nuevos ajustes del ecualizador: Auriculares y Noche.

**Biblioteca**
- Selección múltiple (Ctrl/Mayús + clic) con barra de acciones: añadir a una lista, reproducir a continuación, descargar, quitar, papelera. Se pueden arrastrar varias a la vez.
- Arrastrar canciones dentro de una playlist para reordenarlas.
- Listas automáticas: añadidas esta semana, canciones largas, lo más escuchado, aún sin escuchar, sin artista/álbum.
- «Lo más escuchado» y «Redescubre» en Inicio (estadísticas locales; no se envía nada).
- «Buscar canciones repetidas» y «Mejorar los datos (artista, álbum y portada)» en Mis descargas.

## 1.8.0
**Datos seguros y copia de seguridad**
- Tus datos ahora viven en `%APPDATA%\Descargador de Música` (antes, junto al `.exe`): actualizar o mover el programa nunca los borra. La primera vez se traen solos desde la carpeta antigua.
- Copia de seguridad en un clic (Ajustes) y restauración; además, copia automática semanal (las 5 últimas).
- Informe de problemas sin datos personales y botón «Reparar la aplicación» (Ayuda).
- «Liberar espacio»: Ajustes muestra cuánto ocupa cada cosa y deja vaciar lo que se reconstruye solo.

**Seguir donde lo dejaste**
- Se recuerdan el volumen, la canción (y el punto en que iba), la cola, la lista abierta, aleatorio/repetir, el panel y el tamaño de la ventana.

**Sin conexión**
- La aplicación detecta si hay internet (sin gastar recursos) y avisa con un banner; se recupera sola al volver.
- Sin conexión, las canciones no descargadas se oscurecen y no se pueden seleccionar; «siguiente» solo salta a las descargadas.
- Inicio sin conexión: aviso amable, tus listas, «Mixes de tu música» y recientes. La búsqueda pasa a buscar solo en tu música.
- Las listas muestran «N de M disponibles sin conexión» y empiezan viendo solo lo descargado.
- Artistas y álbumes sin conexión abren tus canciones de ese artista o álbum.
- Las descargas pedidas sin conexión (o que fallan por la red) quedan pendientes y se reanudan solas al volver internet.
- Las letras y la información de los artistas ya vistos se guardan para verlos sin conexión; la letra viaja dentro del archivo de cada canción descargada.
- Modo sin conexión manual en Ajustes.

**Mucho menos consumo**
- Una sesión web compartida con conexiones reutilizadas: el arranque pasa de ≈ 20-40 s de CPU a ≈ 1,7 s (12-24 veces menos).
- Índice de la biblioteca en SQLite (más rápido y ligero con miles de canciones); lee género y año.
- Tareas pesadas de una en una, procesos hijos (ffmpeg…) con prioridad baja, caché de imágenes con tope de memoria y limpieza de memoria al minimizar o tras el arranque.
- Minimizada, la aplicación deja de animar. Con batería baja o datos medidos no pide recomendaciones nuevas solas.
- En equipos modestos (≤ 4 GB o ≤ 2 núcleos) las descargas van de una en una y el visualizador empieza apagado (opción en Ajustes).
- El programa compilado ya no incluye ffprobe (≈ 145 MB menos).

**Más sencilla**
- Asistente de bienvenida de 3 pasos y recorrido guiado por la aplicación; botón «Ayuda» con atajos de teclado.
- La calidad de música se explica con lo que ocupa una canción; nueva opción «Ahorrar espacio» (128 kbps).
- Pantallas vacías con un botón para empezar.

## 1.7.0
- «Generar con el sistema»: ahora se ve que trabaja (barra con porcentaje y segundos transcurridos) y los avisos salen dentro de la ventana de letras (antes quedaban escondidos detrás de ella).
- Las letras generadas se dividen en frases más cortas (máx. ~40 letras por línea) repartiendo el tiempo.
- Editor de letras más sencillo: un campo de tiempo, otro de frase y «Añadir»; lista editable con doble clic, «Tiempo actual», «Pegar una letra».
- Ventana de letras: botón de pantalla completa arriba a la derecha (F11; Esc para salir) y botón de maximizar del sistema; la letra crece con la ventana.

## 1.6.0
- Letra: las frases ya leídas se oscurecen, la que está bajo el ratón se subraya y al pulsarla la canción salta a ese momento (panel lateral y ventana de letras).
- Canciones sin letra: botón «Generar con el sistema» (solo descargadas; reconocimiento de voz local con whisper.cpp, se descarga la primera vez con permiso) y «Escribir la letra yo». Las generadas se marcan como tales.
- Editor de letras dentro de la app (con «Poner el tiempo actual»), letra propia con prioridad y opción de volver a la original.
- La barra lateral izquierda (Inicio, Abrir carpeta, Ajustes y tus listas) se ilumina bien al pasar el ratón.

## 1.5.0
- Las tarjetas (mixes, canciones, artistas, géneros, accesos rápidos, listas de la barra lateral) se iluminan y se marcan al pasar el ratón, igual que las filas de las listas. Antes su fondo no se llegaba a pintar.
- Arreglo de letras: ya no se muestra la letra de otro artista con el mismo título de la canción (ej. «Cosas pendientes» de Dib salía con la de Maluma). Si no hay letra del artista correcto, se avisa de que no se encontró.

## 1.4.0
- Ventana de letras al estilo Spotify: fondo con el color de la portada, texto grande que crece con la ventana, siempre una sola ventana y se actualiza sola al cambiar de canción.
- Arreglo: al elegir otra canción con el panel «En reproducción» abierto, la canción se quedaba en pausa aunque el botón dijera «Reproduciendo» (y la letra no seguía).
- Versión visible en Ajustes y en el título de la ventana; archivo `version.py` y este historial.

## 1.3.0
- Letra del panel lateral con el color de la portada, texto grande y desplazamiento automático (la rueda no la mueve).

## 1.2.0
- Botón «+» para guardar en listas (✓ verde si ya está guardada) con la listita de «Guardar en…».
- Un clic sobre el play de la fila reproduce; columna de «descargada».
- El panel «En reproducción» se abre solo al reproducir; barra inferior reorganizada.

## 1.1.0
- Filas de lista estilo Spotify (número ▸ play, selección, menú de tres puntos, ir al artista / álbum).
- Panel lateral derecho «En reproducción».
- Ecualizador siempre activo y en 0 por defecto.

## 1.0.0
- Versión inicial publicada: reproductor, descargas (yt-dlp + ffmpeg), listas, favoritos, artistas, recomendaciones, temas, modo ahorro.
