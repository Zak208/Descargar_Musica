"""Descarga de audio en segundo plano mediante Chromium (Playwright) como segunda opción a yt-dlp.

Abre la página del vídeo en Chromium headless usando el perfil aislado del usuario (`app_data/chromium_youtube/perfil/`),
captura el flujo de audio no cifrado que reproduce el navegador (o usa el PO-token y cookies frescas del navegador si
YouTube sirve únicamente SABR), descarga el audio y lo convierte con FFmpeg al formato elegido por el usuario.

No elude DRM ni resuelve captchas: si un vídeo requiere iniciar sesión o tiene DRM, informa el motivo limpiamente.
"""
import logging
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qs, quote_plus, urlencode, urlparse, urlunparse

from config import load_settings
from services import chromium_session, deno_service, quality as quality_service
from services.ffmpeg_service import FFmpegService

logger = logging.getLogger(__name__)

DOWNLOAD_ENGINE_SETTING = "yt_download_engine"
VALID_ENGINES = ("auto", "chromium", "ytdlp")
CHUNK_BYTES = 2 * 1024 * 1024
DEFAULT_SOCS_COOKIE = "CAESEwgDEgk0ODE3Nzk3MjQaAmVzIAEaBgiA_LyaBg"

# Preferencia de itag de audio (Opus 160k > AAC 128k > Opus 70k > Opus 50k > resto)
ITAG_PRIORITY = {"251": 100, "140": 90, "250": 80, "249": 70, "139": 60}
STRIP_PLAYBACK_PARAMS = frozenset({"range", "rn", "rbuf", "ump", "srfvp"})


def get_download_engine() -> str:
    val = str(load_settings().get(DOWNLOAD_ENGINE_SETTING, "auto") or "auto").lower()
    return val if val in VALID_ENGINES else "auto"


def available() -> bool:
    return chromium_session.is_browser_installed()


def _extract_video_id(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host == "youtu.be" or host.endswith(".youtu.be"):
        return parsed.path.strip("/").split("/")[0]
    qs = parse_qs(parsed.query)
    if "v" in qs and qs["v"]:
        return qs["v"][0]
    m = re.search(r"/(?:shorts|embed|live)/([A-Za-z0-9_-]{6,})", parsed.path)
    return m.group(1) if m else ""


def _is_local_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1")


def _normalize_watch_url(url: str) -> tuple[str, str]:
    """Devuelve (url_watch, video_id) si es enlace directo de YouTube/local, o ('', '') si es búsqueda."""
    raw = (url or "").strip()
    if _is_local_url(raw):
        return raw, _extract_video_id(raw)
    if raw.startswith(("http://", "https://")):
        host = (urlparse(raw).hostname or "").lower()
        if any(host == h or host.endswith("." + h) for h in ("youtube.com", "youtu.be", "youtube-nocookie.com")):
            vid = _extract_video_id(raw)
            if vid:
                return f"https://www.youtube.com/watch?v={vid}", vid
        raise RuntimeError(f"Enlace no compatible con Chromium: {raw}")
    return "", ""


def _clean_stream_url(url: str, extra_params: dict | None = None) -> str:
    """Elimina parámetros de troceo/UMP del reproductor web para descargar el audio limpio por rangos."""
    parsed = urlparse(url)
    qs = parse_qs(parsed.query, keep_blank_values=True)
    cleaned = {k: v for k, v in qs.items() if k not in STRIP_PLAYBACK_PARAMS}
    if extra_params:
        for k, v in extra_params.items():
            if v is not None:
                cleaned[k] = [str(v)]
    new_query = urlencode(cleaned, doseq=True)
    return urlunparse(parsed._replace(query=new_query))


def _looks_like_audio(head: bytes) -> bool:
    """Comprueba la firma inicial de los formatos de audio habituales (WebM, MP4/M4A, Ogg, MP3, WAV, FLAC)."""
    if len(head) < 12:
        return False
    if head.startswith(b"\x1a\x45\xdf\xa3"):                # WebM / Matroska (EBML)
        return True
    if head[4:8] in (b"ftyp", b"moov", b"mdat", b"styp"):   # MP4 / M4A / fragmented MP4
        return True
    if head.startswith((b"OggS", b"ID3", b"fLaC", b"RIFF")):
        return True
    return head[0] == 0xFF and (head[1] & 0xE0) == 0xE0        # MP3 / ADTS frame sync


def _is_mp4_head(head: bytes) -> bool:
    return len(head) >= 8 and head[4:8] in (b"ftyp", b"moov", b"styp")


def _parse_duration_label(text: str) -> float:
    parts = [int(p) for p in re.findall(r"\d+", text or "")]
    if not parts or len(parts) > 3:
        return 0.0
    total = 0
    for p in parts:
        total = total * 60 + p
    return float(total)


def _search_in_chromium(page, query: str, expected_duration: float = 0.0) -> tuple[str, str]:
    """Busca en YouTube usando Chromium y elige el mejor enlace /watch?v=..."""
    clean_q = query[len("ytsearch1:"):].strip() if query.startswith("ytsearch1:") else query.strip()
    search_url = "https://www.youtube.com/results?search_query=" + quote_plus(clean_q)
    page.goto(search_url, wait_until="domcontentloaded", timeout=30_000)
    try:
        page.wait_for_selector("a#video-title[href*='/watch?v=']", timeout=12_000)
    except Exception:
        pass
    items = page.evaluate("""() => {
        const out = [];
        for (const el of document.querySelectorAll('ytd-video-renderer')) {
            const a = el.querySelector('a#video-title[href*="/watch?v="]');
            if (!a) continue;
            const dur = el.querySelector('span.ytd-thumbnail-overlay-time-status-renderer, badge-shape')?.textContent || '';
            out.push({href: a.getAttribute('href') || '', title: a.textContent || '', dur: dur.trim()});
            if (out.length >= 8) break;
        }
        return out;
    }""")
    if not items:
        raise RuntimeError("No se encontraron resultados en YouTube desde Chromium.")

    def score(item: dict) -> float:
        dur = _parse_duration_label(item.get("dur", ""))
        if expected_duration > 0 and dur > 0:
            return abs(dur - expected_duration)
        return 0.0

    best = min(items, key=score) if expected_duration > 0 else items[0]
    href = best["href"]
    full_url = href if href.startswith("http") else "https://www.youtube.com" + href
    vid = _extract_video_id(full_url)
    if not vid:
        raise RuntimeError("No se pudo obtener el enlace del vídeo en Chromium.")
    return f"https://www.youtube.com/watch?v={vid}", vid


def _stream_score(entry: dict, target_dur: float) -> tuple:
    itag_rank = ITAG_PRIORITY.get(str(entry.get("itag") or ""), 50)
    dur_val = float(entry.get("dur") or 0.0)
    dur_ok = 1 if (target_dur <= 0 or dur_val <= 0 or abs(dur_val - target_dur) <= 5.0) else 0
    bitrate = int(entry.get("bitrate") or 0)
    clen = int(entry.get("clen") or 0)
    return (dur_ok, itag_rank, bitrate, clen)


def _download_stream_via_context(context, url: str, raw_path: Path, clen: int, referer: str,
                                 on_progress=None, is_cancelled=lambda: False) -> bytes:
    """Descarga el flujo de audio usando la pila HTTP de Chromium (cookies + TLS + cabeceras reales)."""
    parsed = urlparse(referer)
    origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else "https://www.youtube.com"
    headers = {"Referer": referer, "Origin": origin}
    t0 = time.monotonic()
    head = b""
    downloaded = 0

    with open(raw_path, "wb") as fh:
        if clen > 0:
            offset = 0
            while offset < clen:
                if is_cancelled():
                    raise RuntimeError("Descarga cancelada por el usuario")
                end = min(offset + CHUNK_BYTES - 1, clen - 1)
                chunk_url = _clean_stream_url(url, {"range": f"{offset}-{end}"})
                resp = context.request.get(chunk_url, headers=headers, timeout=30_000)
                if resp.status not in (200, 206):
                    raise RuntimeError(f"HTTP {resp.status} descargando audio desde Chromium")
                body = resp.body()
                if not body:
                    break
                if offset == 0:
                    head = body[:32]
                    if not _looks_like_audio(head):
                        raise RuntimeError("El flujo recibido de Chromium no contiene audio sin cifrar.")
                fh.write(body)
                downloaded += len(body)
                offset += len(body)
                if on_progress:
                    elapsed = max(0.05, time.monotonic() - t0)
                    speed = downloaded / elapsed
                    eta = max(0, int((clen - downloaded) / speed)) if speed > 0 else 0
                    on_progress({
                        "status": "downloading",
                        "downloaded_bytes": downloaded,
                        "total_bytes": clen,
                        "speed": speed,
                        "eta": eta,
                    })
                if resp.status == 200 and downloaded >= clen:
                    break
        else:
            clean_url = _clean_stream_url(url)
            resp = context.request.get(clean_url, headers=headers, timeout=60_000)
            if resp.status not in (200, 206):
                raise RuntimeError(f"HTTP {resp.status} descargando audio desde Chromium")
            body = resp.body()
            head = body[:32]
            if not _looks_like_audio(head):
                raise RuntimeError("El flujo recibido de Chromium no contiene audio sin cifrar.")
            fh.write(body)
            downloaded = len(body)
            if on_progress:
                elapsed = max(0.05, time.monotonic() - t0)
                on_progress({
                    "status": "downloading",
                    "downloaded_bytes": downloaded,
                    "total_bytes": downloaded,
                    "speed": downloaded / elapsed,
                    "eta": 0,
                })

    if downloaded < 1024:
        raise RuntimeError("El audio descargado desde Chromium está vacío o incompleto.")
    return head


def _convert_with_ffmpeg(raw_path: Path, output_file: Path, format_code: str, head: bytes,
                         ffmpeg_path: str | None = None) -> Path:
    """Convierte el audio capturado por Chromium al formato de salida elegido usando FFmpeg."""
    ffmpeg = ffmpeg_path or FFmpegService.get_ffmpeg_path()
    if not ffmpeg:
        raise RuntimeError("Falta FFmpeg para convertir el audio descargado.")
    codec, bitrate, ext = quality_service.encoder(format_code)
    dest = Path(output_file)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = dest.with_name(f"{dest.stem}.chr_tmp.{ext}")

    cmd = [ffmpeg, "-y", "-hide_banner", "-loglevel", "error", "-i", str(raw_path), "-vn"]
    if codec == "mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", f"{bitrate or '320'}k"]
    elif codec == "m4a":
        if _is_mp4_head(head):
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-c:a", "aac", "-b:a", "192k"]
    elif codec == "flac":
        cmd += ["-c:a", "flac"]
    elif codec == "wav":
        cmd += ["-c:a", "pcm_s16le"]
    else:
        cmd += ["-c:a", "libmp3lame", "-b:a", "320k"]
    cmd.append(str(tmp_out))

    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=180, creationflags=flags)
        if proc.returncode != 0 or not tmp_out.is_file() or tmp_out.stat().st_size < 1024:
            detail = (proc.stderr or "").strip() or f"código {proc.returncode}"
            raise RuntimeError(f"FFmpeg no pudo convertir el audio de Chromium ({detail})")
        os.replace(tmp_out, dest)
        return dest
    finally:
        try:
            tmp_out.unlink(missing_ok=True)
        except OSError:
            pass


def _download_with_po_token(watch_url: str, output_file: Path, format_code: str, ffmpeg_path: str | None,
                            po_token: str, visitor_data: str, on_progress=None) -> Path:
    """Respaldo SABR: usa el PO-token y cookies frescas capturados en Chromium con yt-dlp."""
    from services import ytdlp_loader
    yt = ytdlp_loader.get()
    ext = quality_service.encoder(format_code)[2]
    dest = Path(output_file)
    base = str(dest.with_suffix("")).replace("%", "%%")
    extractor_yt = {"player_client": ["web"], "po_token": [f"web.gvs+{po_token}"]}
    if visitor_data:
        extractor_yt["visitor_data"] = [visitor_data]
    opts = {
        "format": "ba/b",
        "outtmpl": f"{base}.%(ext)s",
        "quiet": True,
        "no_warnings": True,
        "keepvideo": False,
        "noplaylist": True,
        "socket_timeout": 20,
        "retries": 2,
        "postprocessors": [quality_service.postprocessor(format_code)],
        "extractor_args": {"youtube": extractor_yt},
        **deno_service.ytdlp_options(),
    }
    if chromium_session.has_saved_session():
        opts["cookiefile"] = str(chromium_session.cookies_file())
    if ffmpeg_path:
        opts["ffmpeg_location"] = os.path.dirname(ffmpeg_path) if ffmpeg_path.endswith(".exe") else ffmpeg_path
    if on_progress:
        opts["progress_hooks"] = [on_progress]
    with yt.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(watch_url, download=True)
        if info and "entries" in info and info["entries"]:
            info = info["entries"][0]
        produced = Path(os.path.splitext(ydl.prepare_filename(info))[0] + f".{ext}")
    if not produced.is_file():
        raise RuntimeError("No se generó el archivo de audio con el respaldo de Chromium.")
    if produced.resolve() != dest.resolve():
        os.replace(produced, dest)
    return dest


def download_audio(url: str, output_file: str | Path, format_code: str = "320",
                   ffmpeg_path: str | None = None, expected_duration: float = 0.0,
                   on_progress=None, is_cancelled=lambda: False) -> Path:
    """Descarga una canción en segundo plano usando Chromium headless y la convierte al formato indicado."""
    if not available():
        raise RuntimeError("Chromium integrado no está instalado.")
    if is_cancelled():
        raise RuntimeError("Descarga cancelada por el usuario")

    pre_watch_url, pre_vid = _normalize_watch_url(url)
    dest = Path(output_file)
    dest.parent.mkdir(parents=True, exist_ok=True)
    pdir = chromium_session.profile_dir()
    pdir.mkdir(parents=True, exist_ok=True)

    captured_streams: list[dict] = []
    captured_pot: list[str] = []
    target_duration = float(expected_duration or 0.0)
    visitor_data = ""
    watch_url = ""
    raw_fd, raw_tmp = tempfile.mkstemp(dir=str(dest.parent), prefix=".chr_raw_", suffix=".bin")
    os.close(raw_fd)
    raw_path = Path(raw_tmp)

    try:
        chromium_session.ensure_browsers_env()
        with chromium_session.acquire_profile_lock(is_cancelled=is_cancelled):
            from playwright.sync_api import sync_playwright
            with sync_playwright() as p:
                context = p.chromium.launch_persistent_context(
                    str(pdir),
                    channel="chromium",
                    headless=True,
                    ignore_default_args=["--enable-automation"],
                    args=[
                        "--autoplay-policy=no-user-gesture-required",
                        "--mute-audio",
                        "--disable-blink-features=AutomationControlled",
                        "--no-first-run",
                        "--no-default-browser-check",
                    ],
                    locale="es-ES",
                )
                try:
                    if not _is_local_url(url):
                        existing = context.cookies(["https://www.youtube.com"])
                        if not any(c.get("name") == "SOCS" for c in existing):
                            context.add_cookies([{
                                "name": "SOCS",
                                "value": DEFAULT_SOCS_COOKIE,
                                "domain": ".youtube.com",
                                "path": "/",
                            }])

                    page = context.pages[0] if context.pages else context.new_page()
                    watch_url, target_vid = pre_watch_url, pre_vid
                    if not watch_url:
                        watch_url, target_vid = _search_in_chromium(page, url, expected_duration)

                    def on_request(req):
                        r_url = req.url
                        if "videoplayback" not in r_url:
                            return
                        qs = parse_qs(urlparse(r_url).query)
                        pot = (qs.get("pot") or [""])[0]
                        if pot and pot not in captured_pot:
                            captured_pot.append(pot)
                        mime = (qs.get("mime") or [""])[0].lower()
                        if not mime.startswith("audio/"):
                            return
                        try:
                            clen = int((qs.get("clen") or ["0"])[0])
                        except ValueError:
                            clen = 0
                        try:
                            dur = float((qs.get("dur") or ["0"])[0])
                        except ValueError:
                            dur = 0.0
                        captured_streams.append({
                            "url": r_url,
                            "mime": mime,
                            "itag": (qs.get("itag") or [""])[0],
                            "clen": clen,
                            "dur": dur,
                            "bitrate": 0,
                        })

                    page.on("request", on_request)
                    page.goto(watch_url, wait_until="domcontentloaded", timeout=30_000)

                    if not _is_local_url(watch_url):
                        live_cookies = context.cookies()
                        if chromium_session.has_youtube_auth_cookies(live_cookies):
                            chromium_session.save_cookies(live_cookies)

                    meta = page.evaluate("""() => {
                        const pr = window.ytInitialPlayerResponse || null;
                        const ps = pr && pr.playabilityStatus ? pr.playabilityStatus : null;
                        const vd = pr && pr.videoDetails ? pr.videoDetails : null;
                        const sd = pr && pr.streamingData ? pr.streamingData : null;
                        const fmts = (sd && Array.isArray(sd.adaptiveFormats)) ? sd.adaptiveFormats : [];
                        const audioFmts = fmts.filter(f => String(f.mimeType || '').toLowerCase().startsWith('audio/'));
                        const direct = audioFmts.filter(f => f.url && !f.drmFamilies).map(f => ({
                            url: f.url,
                            mime: String(f.mimeType || '').split(';')[0].toLowerCase(),
                            itag: String(f.itag || ''),
                            clen: Number(f.contentLength || 0) || 0,
                            dur: Number(f.approxDurationMs || 0) / 1000.0,
                            bitrate: Number(f.bitrate || 0) || 0,
                        }));
                        const allDrm = audioFmts.length > 0 && audioFmts.every(f => !!f.drmFamilies);
                        const cfg = window.ytcfg && window.ytcfg.get ? window.ytcfg.get('VISITOR_DATA') : '';
                        return {
                            status: ps ? String(ps.status || '') : '',
                            reason: ps ? String(ps.reason || '') : '',
                            lengthSeconds: vd ? Number(vd.lengthSeconds || 0) : 0,
                            allDrm: allDrm,
                            direct: direct,
                            visitorData: String(cfg || ''),
                        };
                    }""")

                    if meta.get("allDrm"):
                        raise RuntimeError("Esta canción está protegida con DRM y no se puede descargar.")
                    status = (meta.get("status") or "").upper()
                    reason = meta.get("reason") or ""
                    if status == "LOGIN_REQUIRED":
                        raise RuntimeError(
                            f"Sign in to confirm you're not a bot ({reason or 'LOGIN_REQUIRED en Chromium'})"
                        )
                    if status in ("UNPLAYABLE", "ERROR"):
                        raise RuntimeError(reason or "This video is unavailable")
                    if meta.get("lengthSeconds"):
                        target_duration = float(meta["lengthSeconds"])
                    visitor_data = meta.get("visitorData") or ""

                    # Esperamos hasta ~12 s a que el reproductor de Chromium solicite el audio real (no un anuncio)
                    wait_deadline = time.monotonic() + 12.0
                    while time.monotonic() < wait_deadline and not is_cancelled():
                        ad_showing = False
                        current_vid = ""
                        try:
                            st = page.evaluate("""() => {
                                const mp = document.querySelector('#movie_player');
                                const v = document.querySelector('video, audio');
                                if (v && v.paused && !document.querySelector('#movie_player.ad-showing')) {
                                    v.muted = true;
                                    v.play().catch(() => {});
                                }
                                return {
                                    ad: !!document.querySelector('#movie_player.ad-showing'),
                                    vid: mp && mp.getVideoData ? (mp.getVideoData().video_id || '') : ''
                                };
                            }""")
                            ad_showing = bool(st.get("ad"))
                            current_vid = st.get("vid") or ""
                        except Exception:
                            pass
                        vid_match = (not target_vid) or (not current_vid) or (current_vid == target_vid)
                        if captured_streams and not ad_showing and vid_match:
                            if any(
                                target_duration <= 0 or s["dur"] <= 0 or abs(s["dur"] - target_duration) <= 5.0
                                for s in captured_streams
                            ):
                                break
                        page.wait_for_timeout(250)

                    if is_cancelled():
                        raise RuntimeError("Descarga cancelada por el usuario")

                    # Ordenamos los candidatos: primero flujos capturados del propio reproductor, luego directos de adaptiveFormats
                    pot_val = captured_pot[-1] if captured_pot else ""
                    candidates = list(captured_streams)
                    for d_fmt in meta.get("direct") or []:
                        d_url = d_fmt["url"]
                        if pot_val and "pot=" not in d_url:
                            d_url = _clean_stream_url(d_url, {"pot": pot_val})
                        candidates.append({**d_fmt, "url": d_url})
                    candidates.sort(key=lambda e: _stream_score(e, target_duration), reverse=True)

                    head = b""
                    last_err = None
                    downloaded_ok = False
                    for cand in candidates[:4]:
                        if is_cancelled():
                            raise RuntimeError("Descarga cancelada por el usuario")
                        try:
                            head = _download_stream_via_context(
                                context=context,
                                url=cand["url"],
                                raw_path=raw_path,
                                clen=int(cand.get("clen") or 0),
                                referer=watch_url,
                                on_progress=on_progress,
                                is_cancelled=is_cancelled,
                            )
                            downloaded_ok = True
                            break
                        except Exception as e:
                            last_err = e
                            logger.info(f"Candidato de audio Chromium falló ({cand.get('itag')}): {e}")

                    if downloaded_ok:
                        if on_progress:
                            on_progress({"status": "finished"})
                        return _convert_with_ffmpeg(raw_path, dest, format_code, head, ffmpeg_path)
                finally:
                    try:
                        context.close()
                    except Exception:
                        pass

        # Respaldo SABR: si el reproductor solo envió POST con PO-token, lo aprovechamos con yt-dlp + cookies de Chromium
        if captured_pot and not _is_local_url(watch_url) and not is_cancelled():
            logger.info("YouTube usó SABR en Chromium; probando descarga asistida con el PO-token del navegador.")
            return _download_with_po_token(
                watch_url=watch_url,
                output_file=dest,
                format_code=format_code,
                ffmpeg_path=ffmpeg_path,
                po_token=captured_pot[-1],
                visitor_data=visitor_data,
                on_progress=on_progress,
            )

        raise RuntimeError(str(last_err) if last_err else "Chromium no pudo capturar el flujo de audio de esta canción.")
    finally:
        try:
            raw_path.unlink(missing_ok=True)
        except OSError:
            pass
