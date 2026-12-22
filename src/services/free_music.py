"""Música libre: canciones con licencia Creative Commons o de dominio público del Internet Archive (sellos «netlabels»).

Es una fuente legal, gratuita y sin cuenta que no depende de YouTube: funciona aunque YouTube frene la conexión. Solo se
muestran publicaciones que declaran una licencia libre; el resto se descarta.
"""
import logging
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from PySide6.QtCore import QThread, Signal

from services import http
from services.timefmt import format_duration

logger = logging.getLogger(__name__)

SITE = "https://archive.org"
FILES = SITE + "/download/"
BUSY = "archivo libre ocupado"          # lo traduce ui.friendly (y no se confunde con un bloqueo de YouTube)
MAX_ALBUMS = 14
MAX_TRACKS = 60
PER_ALBUM = 4                           # al buscar por estilo, pocas de cada disco: hay más variedad
MIN_S, MAX_S = 30, 20 * 60              # fuera quedan las sintonías y las sesiones de una hora

# (nombre del botón, palabras con las que lo etiquetan los sellos)
GENRES = (("Rock", ("rock",)), ("Pop", ("pop",)), ("Electrónica", ("electronic", "electronica")),
          ("Hip hop", ("hip-hop", "hiphop", "rap")), ("Jazz", ("jazz",)), ("Piano", ("piano",)),
          ("Reggae", ("reggae", "dub")), ("Latina", ("latin", "cumbia", "salsa")))


def is_free(info) -> bool:
    """¿Esta canción (o dirección) es del catálogo libre? Se sabe por su dirección, así vale también para las guardadas."""
    url = info.get("url") if isinstance(info, dict) else info
    return str(url or "").startswith(FILES)


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text or "").lower())
    return "".join(c for c in text if not unicodedata.combining(c))


def genre_words(query: str) -> tuple:
    """Etiquetas que corresponden a ese estilo («electrónica» también se etiqueta «electronic»), o () si no es un estilo."""
    wanted = fold(query).strip()
    return next((words for name, words in GENRES if wanted == fold(name) or wanted in words), ())


def license_name(url: str) -> str:
    """«CC BY-NC 3.0», «CC0», «Dominio público»; vacío si la dirección no es de una licencia libre."""
    url = str(url or "").lower()
    found = re.search(r"creativecommons\.org/licenses/([a-z-]+)/(\d\.\d)", url)
    if found:
        return f"CC {found.group(1).upper()} {found.group(2)}"
    if "creativecommons.org/publicdomain/zero" in url:
        return "CC0"
    if "creativecommons.org/publicdomain/" in url or "creativecommons.org/licenses/publicdomain" in url:
        return "Dominio público"
    return ""


def credit(info: dict) -> str:
    """Autoría y licencia que se guardan dentro del archivo (las licencias piden citar al autor)."""
    page = f"{SITE}/details/{str(info.get('url'))[len(FILES):].split('/')[0]}"
    return f"{info.get('uploader', '')} · {info.get('license') or 'Licencia libre'} · {page}"


def build_query(text: str) -> str:
    base = "collection:netlabels AND mediatype:audio AND licenseurl:*creativecommons*"
    genre = genre_words(text)
    if genre:
        return f"{base} AND subject:({' OR '.join(genre)})"
    # solo letras y números: así lo que se escribe nunca se interpreta como órdenes del buscador
    words = re.findall(r"\w+", text)[:8]
    if not words:
        return ""
    return base + "".join(f' AND (title:"{w}" OR creator:"{w}" OR subject:"{w}" OR description:"{w}")' for w in words)


def _text(value) -> str:
    if isinstance(value, list):
        value = value[0] if value else ""
    return str(value or "").strip()


def _seconds(value) -> float:
    """«240.9» o «06:00»."""
    try:
        total = 0.0
        for part in str(value or "0").split(":"):
            total = total * 60 + float(part)
        return total
    except ValueError:
        return 0.0


def clean_title(title: str, artist: str, filename: str) -> str:
    """Muchos títulos son el nombre del archivo: «Aydio_-_02_-_Deltitnu» → «Deltitnu»."""
    text = title or re.sub(r"\.\w+$", "", filename.rsplit("/", 1)[-1])
    if " " not in text:
        text = text.replace("_", " ")
    text = original = text.strip()
    for _ in range(3):
        text = re.sub(r"^\d{1,3}\s*[-._)]+\s*(?=\S)", "", text)
        if artist and fold(text).startswith(fold(artist)):
            text = re.sub(r"^\s*[-–:]+\s*(?=\S)", "", text[len(artist):]) if re.match(r"\s*[-–:]", text[len(artist):]) else text
    return text.strip() or original


def parse_item(data: dict) -> list:
    """Canciones de una publicación: el mejor MP3 de cada una. Lista vacía si no es libre o no se puede bajar."""
    meta = data.get("metadata") or {}
    ident, lic = _text(meta.get("identifier")), license_name(_text(meta.get("licenseurl")))
    if not ident or not lic or _text(meta.get("access-restricted-item")) == "true" or data.get("is_dark"):
        return []
    best, order = {}, []
    names = {f.get("name"): f for f in data.get("files") or []}
    for f in data.get("files") or []:
        if "MP3" not in str(f.get("format", "")) or str(f.get("private", "")) == "true" or not f.get("name"):
            continue
        key = f.get("original") if f.get("source") == "derivative" and f.get("original") else f["name"]
        if key not in best:
            order.append(key)
        if key not in best or int(f.get("size") or 0) > int(best[key].get("size") or 0):
            best[key] = f
    out = []
    for key in order:
        f, src = best[key], names.get(key) or {}
        secs = _seconds(f.get("length") or src.get("length"))
        if not MIN_S <= secs <= MAX_S:
            continue
        info = {**f, **{k: v for k, v in src.items() if v}}         # el original suele llevar las etiquetas completas
        artist = _text(info.get("artist")) or _text(info.get("creator")) or _text(meta.get("creator")) or "Artista independiente"
        out.append({
            "id": f"ia:{ident}/{f['name']}",
            "title": clean_title(_text(info.get("title")), artist, f["name"]),
            "uploader": artist,
            "album": _text(info.get("album")) or _text(meta.get("title")),
            "url": f"{FILES}{quote(ident)}/{quote(f['name'])}",
            "thumbnail": f"{SITE}/services/img/{quote(ident)}",
            "duration_secs": int(secs),
            "duration_str": format_duration(int(secs)),
            "license": lic,
        })
    return out


def order_tracks(albums: list, query: str) -> list:
    """Por estilo: unas pocas de cada disco, alternadas. Por nombre: primero las que llevan lo buscado en título o artista."""
    if genre_words(query):
        rounds = [a[i] for i in range(PER_ALBUM) for a in albums if i < len(a)]
        return rounds[:MAX_TRACKS]
    words = [fold(w) for w in re.findall(r"\w+", query)]
    tracks = [t for a in albums for t in a]

    def missing(t):
        return sum(w not in fold(f"{t['title']} {t['uploader']}") for w in words)
    return sorted(tracks, key=missing)[:MAX_TRACKS]


def _album(ident: str) -> list | None:
    try:
        r = http.get(f"{SITE}/metadata/{quote(ident)}", timeout=12)
        r.raise_for_status()
        return parse_item(r.json())
    except Exception as e:
        logger.info(f"Música libre: no se pudo leer {ident}: {e}")
        return None


def search(query: str, is_cancelled=lambda: False) -> list:
    q = build_query(query)
    if not q:
        return []
    r = http.get(f"{SITE}/advancedsearch.php", timeout=15, params={
        "q": q, "fl[]": "identifier", "rows": MAX_ALBUMS, "output": "json", "sort[]": "downloads desc"})
    if r.status_code != 200:
        raise RuntimeError(BUSY)
    ids = [d["identifier"] for d in (r.json().get("response") or {}).get("docs") or [] if d.get("identifier")]
    if not ids or is_cancelled():
        return []
    with ThreadPoolExecutor(max_workers=5) as pool:
        albums = list(pool.map(lambda i: None if is_cancelled() else _album(i), ids))
    if all(a is None for a in albums):
        raise RuntimeError(BUSY)
    return order_tracks([a for a in albums if a], query)


class FreeMusicWorker(QThread):
    results_ready = Signal(list)
    error_occurred = Signal(str)

    def __init__(self, query: str, parent=None):
        super().__init__(parent)
        self.query = query.strip()
        self.is_cancelled = False

    def run(self):
        try:
            tracks = search(self.query, lambda: self.is_cancelled)
            if not self.is_cancelled:
                self.results_ready.emit(tracks)
        except Exception as e:
            logger.warning(f"Música libre: la búsqueda ha fallado: {e}")
            if not self.is_cancelled:
                self.error_occurred.emit(str(e))
