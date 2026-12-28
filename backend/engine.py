from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, AsyncGenerator
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import yt_dlp
from yt_dlp.utils import DownloadCancelled, DownloadError

from .browser_sniffer import is_playwright_available, sniff_js_page_media
from .config import BASE_DIR, COOKIES_FILE
from .database import Database
from .scanner import classify_media_url, scan_page_media
from .security import SecurityError, format_user_error, validate_public_url

PRESETS: dict[str, dict[str, Any]] = {
    "best_mkv": {
        "label": "Best of Best (Max Original / MKV)",
        "format": "bestvideo*+bestaudio/best",
        "merge_output_format": "mkv",
        "audio_only": False,
    },
    "best_mp4": {
        "label": "Best Video (MP4)",
        "format": "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo*+bestaudio[ext=m4a]/bestvideo*+bestaudio[acodec^=mp4a]/bestvideo*+bestaudio/best",
        "merge_output_format": "mp4",
        "audio_only": False,
    },
    "2160p": {
        "label": "4K Ultra HD (2160p)",
        "format": "bestvideo[height<=2160][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=2160]+bestaudio[ext=m4a]/bestvideo[height<=2160]+bestaudio[acodec^=mp4a]/bestvideo[height<=2160]+bestaudio/best[height<=2160]/best",
        "merge_output_format": "mp4",
        "audio_only": False,
    },
    "1080p": {
        "label": "Full HD (1080p)",
        "format": "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio[acodec^=mp4a]/bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
        "merge_output_format": "mp4",
        "audio_only": False,
    },
    "720p": {
        "label": "HD (720p)",
        "format": "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio[acodec^=mp4a]/bestvideo[height<=720]+bestaudio/best[height<=720]/best",
        "merge_output_format": "mp4",
        "audio_only": False,
    },
    "480p": {
        "label": "SD (480p)",
        "format": "bestvideo[height<=480][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=480]+bestaudio[ext=m4a]/bestvideo[height<=480]+bestaudio[acodec^=mp4a]/bestvideo[height<=480]+bestaudio/best[height<=480]/best",
        "merge_output_format": "mp4",
        "audio_only": False,
    },
    "audio_mp3": {
        "label": "Audio Only (MP3 320k)",
        "format": "bestaudio/best",
        "audio_only": True,
        "audio_codec": "mp3",
        "audio_quality": "320",
    },
    "audio_m4a": {
        "label": "Audio Only (M4A)",
        "format": "bestaudio[ext=m4a]/bestaudio/best",
        "audio_only": True,
        "audio_codec": "m4a",
        "audio_quality": "0",
    },
    "audio_flac": {
        "label": "Audio Only (FLAC Lossless)",
        "format": "bestaudio/best",
        "audio_only": True,
        "audio_codec": "flac",
        "audio_quality": "0",
    },
    "audio_opus": {
        "label": "Audio Only (Opus)",
        "format": "bestaudio/best",
        "audio_only": True,
        "audio_codec": "opus",
        "audio_quality": "0",
    },
}

DIRECT_STREAM_EXTS = (".m3u8", ".mpd", ".mp4", ".webm", ".mkv", ".mov", ".m4v", ".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus")


def _normalize_media_url(url: str, *, allow_playlist: bool = False) -> str:
    """Normalize mobile YouTube URLs and strip Mix/Radio params when downloading a single video."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if host in ("m.youtube.com", "music.youtube.com") and parsed.path == "/watch":
        netloc = "www.youtube.com"
        params = parse_qsl(parsed.query, keep_blank_values=True)
        if not allow_playlist:
            params = [(k, v) for (k, v) in params if k not in ("list", "start_radio", "index", "ra")]
        return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, urlencode(params), ""))
    if host in ("www.youtube.com", "youtube.com") and parsed.path == "/watch" and not allow_playlist:
        params = parse_qsl(parsed.query, keep_blank_values=True)
        filtered = [(k, v) for (k, v) in params if k not in ("list", "start_radio", "index")]
        if len(filtered) != len(params):
            return urlunparse((parsed.scheme, parsed.netloc, parsed.path, parsed.params, urlencode(filtered), ""))
    return url


def _is_youtube_url(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be")


def _is_youtube_split_stream(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return host == "googlevideo.com" or host.endswith(".googlevideo.com")


def _ensure_mp4_compatible_audio(path: Path) -> None:
    """If an .mp4 file has a non-MP4-universal audio codec (e.g. opus/vorbis), transcode only audio to AAC."""
    if path.suffix.lower() != ".mp4" or not path.exists():
        return
    try:
        out = subprocess.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a",
                "-show_entries",
                "stream=codec_name",
                "-of",
                "csv=p=0",
                str(path),
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
    except Exception:
        return
    codecs = [line.strip().lower() for line in out.splitlines() if line.strip()]
    if not codecs:
        return
    universal_mp4_audio = {"aac", "mp3", "ac3", "eac3", "alac"}
    if all(c in universal_mp4_audio for c in codecs):
        return
    tmp_path = path.with_name(f".{path.stem}.aac_fix{path.suffix}")
    try:
        res = subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-map",
                "0",
                "-c",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                str(tmp_path),
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=300,
        )
        if res.returncode == 0 and tmp_path.exists() and tmp_path.stat().st_size > 0:
            tmp_path.replace(path)
        elif tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
    except Exception:
        tmp_path.unlink(missing_ok=True)


def _is_youtube_bot_error(msg: str) -> bool:
    lower = (msg or "").lower()
    return any(
        k in lower
        for k in (
            "sign in to confirm",
            "not a bot",
            "failed to extract any player response",
            "unable to extract initial player response",
            "http error 429",
            "too many requests",
        )
    )


def _is_cloud_mode() -> bool:
    return os.environ.get("DOWNVID_CLOUD_MODE", "").lower() in ("1", "true", "yes")


def _parse_timestamp_seconds(ts: str) -> float | None:
    """Parse HH:MM:SS, MM:SS, or raw seconds into float seconds."""
    text = (ts or "").strip()
    if not text:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", text):
        return float(text)
    parts = text.split(":")
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    return None


def _sanitize_filename(name: str, fallback: str = "video") -> str:
    cleaned = re.sub(r'[\\/*?:"<>|\r\n\t]+', "_", (name or "").strip())
    cleaned = cleaned.strip(". ")
    return (cleaned[:140] or fallback)


def _gallery_dl_bin() -> str | None:
    venv_bin = BASE_DIR / ".venv" / "bin" / "gallery-dl"
    if venv_bin.exists():
        return str(venv_bin)
    return shutil.which("gallery-dl")


def _gallery_dl_supports(url: str) -> bool:
    try:
        import gallery_dl.extractor as gdl_extractor

        ext = gdl_extractor.find(url)
        return ext is not None
    except Exception:
        return False


_SITES_CACHE: dict[str, Any] | None = None


def _load_sites_cache() -> dict[str, Any]:
    global _SITES_CACHE
    if _SITES_CACHE is not None:
        return _SITES_CACHE
    extractors = yt_dlp.extractor.list_extractors()
    items: list[dict[str, str]] = []
    for ext in extractors:
        ie_name = getattr(ext, "IE_NAME", "")
        if not ie_name or ie_name == "generic":
            continue
        desc = getattr(ext, "IE_DESC", "") or ""
        items.append({"name": ie_name, "description": desc if isinstance(desc, str) else ""})

    gdl_count = 0
    try:
        import gallery_dl.extractor as gdl_extractor

        gdl_count = len(gdl_extractor.extractors())
    except Exception:
        pass

    _SITES_CACHE = {
        "total_ytdlp": len(extractors),
        "total_gallery_dl": gdl_count,
        "items": items,
    }
    return _SITES_CACHE


def list_supported_sites(query: str = "", limit: int = 250) -> dict[str, Any]:
    cache = _load_sites_cache()
    q = (query or "").strip().lower()
    if q:
        matched = [s for s in cache["items"] if q in s["name"].lower() or q in s["description"].lower()]
    else:
        matched = cache["items"]

    return {
        "total_ytdlp": cache["total_ytdlp"],
        "total_gallery_dl": cache["total_gallery_dl"],
        "matched": len(matched),
        "sites": matched[:limit],
    }


def get_engine_versions() -> dict[str, Any]:
    ffmpeg_ver = ""
    try:
        out = subprocess.check_output(["ffmpeg", "-version"], text=True, stderr=subprocess.DEVNULL, timeout=5)
        ffmpeg_ver = out.splitlines()[0].split("Copyright")[0].strip()
    except Exception:
        ffmpeg_ver = "not found"

    gdl_ver = "not installed"
    try:
        import gallery_dl

        gdl_ver = getattr(gallery_dl, "__version__", "installed")
    except Exception:
        pass

    return {
        "yt_dlp": yt_dlp.version.__version__,
        "ffmpeg": ffmpeg_ver,
        "gallery_dl": gdl_ver,
        "playwright": "chromium" if is_playwright_available() else "not installed",
        "python": sys.version.split()[0],
    }


def _detect_js_runtimes() -> dict[str, dict[str, str]]:
    """Detect installed JS runtimes so yt-dlp can solve YouTube EJS challenges."""
    runtimes: dict[str, dict[str, str]] = {}
    for name in ("deno", "node", "bun", "qjs"):
        path = shutil.which(name)
        if path:
            key = "quickjs" if name == "qjs" else name
            runtimes[key] = {"path": path}
    return runtimes


_FFMPEG_HLS_FLAGS_CACHE: list[str] | None = None


def _detect_ffmpeg_hls_flags() -> list[str]:
    """Detect supported FFmpeg HLS demuxer flags so non-standard CDN segment extensions work cleanly."""
    global _FFMPEG_HLS_FLAGS_CACHE
    if _FFMPEG_HLS_FLAGS_CACHE is not None:
        return list(_FFMPEG_HLS_FLAGS_CACHE)
    flags: list[str] = []
    try:
        out = subprocess.check_output(
            ["ffmpeg", "-hide_banner", "-h", "demuxer=hls"],
            text=True,
            stderr=subprocess.STDOUT,
            timeout=5,
        )
        if "-allowed_extensions" in out:
            flags.extend(["-allowed_extensions", "ALL"])
        if "-allowed_segment_extensions" in out:
            flags.extend(["-allowed_segment_extensions", "ALL"])
        if "-extension_picky" in out:
            flags.extend(["-extension_picky", "0"])
    except Exception:
        flags = ["-allowed_extensions", "ALL"]
    _FFMPEG_HLS_FLAGS_CACHE = flags
    return list(flags)


def _build_common_ydl_opts(settings: dict[str, Any], options: dict[str, Any]) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "ignoreerrors": False,
        "nocolor": True,
        "socket_timeout": 25,
        "retries": 10,
        "fragment_retries": 10,
        "file_access_retries": 5,
        "extractor_retries": 3,
        "concurrent_fragment_downloads": 4,
        "http_chunk_size": 10 * 1024 * 1024,  # 10 MB chunks reduce YouTube throttling/403 on large files
        "continuedl": True,
        "hls_prefer_native": True,
    }

    hls_flags = _detect_ffmpeg_hls_flags()
    if hls_flags:
        opts["external_downloader_args"] = {"ffmpeg_i": hls_flags}

    js_runtimes = _detect_js_runtimes()
    if js_runtimes:
        opts["js_runtimes"] = js_runtimes

    # Custom headers (Referer, Origin, User-Agent, etc.)
    headers: dict[str, str] = {}
    if options.get("referer"):
        headers["Referer"] = str(options["referer"]).strip()
    if options.get("origin"):
        headers["Origin"] = str(options["origin"]).strip()
    if options.get("user_agent"):
        headers["User-Agent"] = str(options["user_agent"]).strip()
    if headers:
        opts["http_headers"] = headers

    # Cookies: uploaded cookies.txt or browser cookies
    cookies_browser = (options.get("cookies_browser") if options.get("cookies_browser") is not None else settings.get("cookies_browser", "")) or ""
    has_cookies = False
    if COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0 and options.get("use_cookies_file", True):
        opts["cookiefile"] = str(COOKIES_FILE)
        has_cookies = True
    elif cookies_browser:
        opts["cookiesfrombrowser"] = (cookies_browser,)
        has_cookies = True

    # On cloud datacenter IPs (e.g. Render) without cookies, prefer YouTube Innertube API clients
    # (android_vr / tv / ios) because YouTube's web HTML frequently hits consent/sorry pages on cloud IPs
    if _is_cloud_mode():
        opts["source_address"] = "0.0.0.0"  # Force IPv4 to avoid container IPv6 hangs with YouTube
        if not has_cookies:
            opts["extractor_args"] = {
                "youtube": {
                    "player_client": ["android_vr", "tv_embedded", "ios", "mweb", "web"],
                    "skip": ["webpage"],
                }
            }

    return opts


def inspect_url_sync(url: str, settings: dict[str, Any], options: dict[str, Any] | None = None) -> dict[str, Any]:
    """Inspect a URL using yt-dlp, with automatic fallback to Deep Page Scan and gallery-dl detection."""
    options = options or {}
    clean_url = validate_public_url(url)
    engine_pref = options.get("engine", "auto")

    # Explicit deep page scan
    if engine_pref == "scan":
        scan = scan_page_media(clean_url, _extract_custom_headers(options))
        return {
            "mode": "scan",
            "url": clean_url,
            "title": scan["page_title"],
            "thumbnail": scan["thumbnail"],
            "extractor": "Deep Page Scanner",
            "is_playlist": False,
            "formats": [],
            "candidates": scan["candidates"],
            "gallery_dl_supported": _gallery_dl_supports(clean_url),
        }

    # Explicit headless browser JS stream sniff
    if engine_pref == "browser":
        bs = sniff_js_page_media(clean_url, _extract_custom_headers(options))
        if bs.get("drm_detected"):
            raise RuntimeError(format_user_error("This video is DRM protected"))
        if bs.get("antibot_blocked"):
            raise RuntimeError(
                "This site requires a browser verification check. Play the video in your browser and use the "
                "DownVid Companion Extension ('sites' tab) to capture its stream."
            )
        return {
            "mode": "scan",
            "url": clean_url,
            "title": bs["page_title"],
            "thumbnail": bs["thumbnail"],
            "extractor": "Headless Browser (Playwright)",
            "is_playlist": False,
            "formats": [],
            "candidates": bs["candidates"],
            "gallery_dl_supported": _gallery_dl_supports(clean_url),
            "fallback_note": "Detected dynamically loaded streams via headless Chromium.",
        }

    # Try yt-dlp metadata extraction first
    inspect_url = _normalize_media_url(clean_url, allow_playlist=bool(options.get("allow_playlist", True)))
    ydl_opts = _build_common_ydl_opts(settings, options)
    ydl_opts.update(
        {
            "extract_flat": "in_playlist",
            "noplaylist": not bool(options.get("allow_playlist", True)),
            "skip_download": True,
        }
    )

    ytdlp_error = ""
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(inspect_url, download=False)
            if info:
                return _format_inspection_result(inspect_url, info)
    except Exception as exc:
        ytdlp_error = format_user_error(str(exc))

    # On YouTube cloud-IP bot check, retry with alternate non-web player clients before failing
    if _is_youtube_url(inspect_url) and _is_youtube_bot_error(ytdlp_error):
        alt_opts = dict(ydl_opts)
        alt_opts["extractor_args"] = {"youtube": {"player_client": ["ios", "android_vr", "tv_embedded"], "skip": ["webpage"]}}
        try:
            with yt_dlp.YoutubeDL(alt_opts) as ydl:
                info = ydl.extract_info(inspect_url, download=False)
                if info:
                    return _format_inspection_result(inspect_url, info)
        except Exception as exc2:
            ytdlp_error = format_user_error(str(exc2))

        raise RuntimeError(
            "YouTube blocked this cloud server IP. Upload a cookies.txt file once in Settings → Authentication "
            "(or connect to your local ./start.sh server)."
        )

    # If yt-dlp failed, check DRM first — never scan around DRM
    if "protected by DRM" in ytdlp_error:
        raise RuntimeError(ytdlp_error)

    # Check gallery-dl support
    gdl_ok = _gallery_dl_supports(clean_url)

    # Try deep page scan fallback to catch embedded HTML5 / HLS / DASH videos
    scan_candidates: list[dict[str, Any]] = []
    scan_title = ""
    scan_thumb = ""
    antibot_blocked = False
    try:
        scan = scan_page_media(clean_url, _extract_custom_headers(options))
        scan_candidates = scan.get("candidates", [])
        scan_title = scan.get("page_title", "")
        scan_thumb = scan.get("thumbnail", "")
        antibot_blocked = bool(scan.get("antibot_blocked"))
    except Exception:
        pass

    if scan_candidates:
        return {
            "mode": "scan",
            "url": clean_url,
            "title": scan_title or clean_url,
            "thumbnail": scan_thumb,
            "extractor": "Deep Page Scanner (Fallback)",
            "is_playlist": False,
            "formats": [],
            "candidates": scan_candidates,
            "gallery_dl_supported": gdl_ok,
            "fallback_note": "Standard extractor didn't match this page, so Deep Page Scan discovered embedded media streams.",
        }

    if gdl_ok:
        return {
            "mode": "gallery_dl",
            "url": clean_url,
            "title": urlparse(clean_url).hostname or clean_url,
            "thumbnail": "",
            "extractor": "gallery-dl",
            "is_playlist": False,
            "formats": [],
            "candidates": [],
            "gallery_dl_supported": True,
            "fallback_note": "Supported by the gallery-dl engine (images, galleries & social media posts).",
        }

    # Try headless browser JS sniffer if static HTML scan found nothing and wasn't anti-bot blocked
    if not antibot_blocked and is_playwright_available():
        try:
            bs = sniff_js_page_media(clean_url, _extract_custom_headers(options))
            if bs.get("drm_detected"):
                raise RuntimeError(format_user_error("This video is DRM protected"))
            if bs.get("antibot_blocked"):
                antibot_blocked = True
            elif bs.get("candidates"):
                return {
                    "mode": "scan",
                    "url": clean_url,
                    "title": bs["page_title"] or clean_url,
                    "thumbnail": bs["thumbnail"],
                    "extractor": "Headless Browser (Playwright)",
                    "is_playlist": False,
                    "formats": [],
                    "candidates": bs["candidates"],
                    "gallery_dl_supported": gdl_ok,
                    "fallback_note": "Detected JavaScript-loaded media streams via headless Chromium.",
                }
        except RuntimeError:
            raise
        except Exception:
            pass

    if antibot_blocked:
        raise RuntimeError(
            "This site uses a browser anti-bot check. Play the video in your browser and use the "
            "DownVid Companion Extension (see the 'sites' tab) to capture its stream directly."
        )

    if "unsupported url" in ytdlp_error.lower():
        raise RuntimeError(
            "This site isn't directly supported and loads video dynamically via JavaScript. "
            "Play the video in your browser and use the DownVid Companion Extension (see the 'sites' tab) "
            "to sniff and save the stream in 1 click."
        )

    raise RuntimeError(ytdlp_error or "Could not extract media from this URL.")


def _extract_custom_headers(options: dict[str, Any]) -> dict[str, str]:
    headers: dict[str, str] = {}
    if options.get("referer"):
        headers["Referer"] = str(options["referer"]).strip()
    if options.get("user_agent"):
        headers["User-Agent"] = str(options["user_agent"]).strip()
    return headers


def _format_inspection_result(url: str, info: dict[str, Any]) -> dict[str, Any]:
    is_playlist = info.get("_type") in ("playlist", "multi_video") and bool(info.get("entries"))
    entries_preview: list[dict[str, Any]] = []
    if is_playlist:
        raw_entries = list(info.get("entries") or [])
        for idx, entry in enumerate(raw_entries[:100], start=1):
            if not entry:
                continue
            entries_preview.append(
                {
                    "index": idx,
                    "id": entry.get("id") or str(idx),
                    "title": entry.get("title") or f"Item {idx}",
                    "url": entry.get("url") or entry.get("webpage_url") or "",
                    "duration": entry.get("duration"),
                    "thumbnail": entry.get("thumbnail") or (entry.get("thumbnails")[0]["url"] if entry.get("thumbnails") else ""),
                }
            )
        return {
            "mode": "yt_dlp",
            "url": info.get("webpage_url") or url,
            "title": info.get("title") or "Playlist",
            "uploader": info.get("uploader") or info.get("channel") or "",
            "thumbnail": info.get("thumbnail") or (entries_preview[0]["thumbnail"] if entries_preview else ""),
            "duration": None,
            "extractor": info.get("extractor_key") or info.get("extractor") or "yt-dlp",
            "is_playlist": True,
            "playlist_count": len(raw_entries),
            "entries": entries_preview,
            "formats": [],
            "subtitles": [],
            "candidates": [],
            "gallery_dl_supported": _gallery_dl_supports(url),
        }

    raw_formats = info.get("formats") or []
    clean_formats: list[dict[str, Any]] = []
    for f in raw_formats:
        vcodec = f.get("vcodec") or "none"
        acodec = f.get("acodec") or "none"
        if vcodec == "none" and acodec == "none":
            continue
        ext = f.get("ext") or ""
        height = f.get("height")
        width = f.get("width")
        fps = f.get("fps")
        tbr = f.get("tbr") or f.get("abr") or f.get("vbr")
        filesize = f.get("filesize") or f.get("filesize_approx")
        kind = "both" if (vcodec != "none" and acodec != "none") else ("video" if vcodec != "none" else "audio")
        resolution = f"{width}x{height}" if (width and height) else (f"{height}p" if height else ("Audio" if kind == "audio" else f.get("resolution") or "unknown"))
        clean_formats.append(
            {
                "format_id": str(f.get("format_id", "")),
                "ext": ext,
                "kind": kind,
                "resolution": resolution,
                "height": height or 0,
                "fps": fps,
                "vcodec": "" if vcodec == "none" else vcodec.split(".")[0],
                "acodec": "" if acodec == "none" else acodec.split(".")[0],
                "tbr": round(tbr, 1) if isinstance(tbr, (int, float)) else None,
                "filesize": filesize,
                "note": f.get("format_note") or "",
            }
        )

    # Sort best video first, then audio
    clean_formats.sort(
        key=lambda x: (
            0 if x["kind"] == "both" else (1 if x["kind"] == "video" else 2),
            -(x["height"] or 0),
            -(x["tbr"] or 0),
        )
    )

    subs = sorted(set(list((info.get("subtitles") or {}).keys()) + list((info.get("automatic_captions") or {}).keys())))

    return {
        "mode": "yt_dlp",
        "url": info.get("webpage_url") or url,
        "title": info.get("title") or "Untitled Media",
        "uploader": info.get("uploader") or info.get("channel") or "",
        "thumbnail": info.get("thumbnail") or "",
        "duration": info.get("duration"),
        "view_count": info.get("view_count"),
        "extractor": info.get("extractor_key") or info.get("extractor") or "yt-dlp",
        "is_playlist": False,
        "playlist_count": 0,
        "entries": [],
        "formats": clean_formats[:80],
        "subtitles": subs[:60],
        "candidates": [],
        "gallery_dl_supported": _gallery_dl_supports(url),
    }


class DownloadManager:
    def __init__(self, db: Database) -> None:
        self.db = db
        self._loop: asyncio.AbstractEventLoop | None = None
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._workers: list[asyncio.Task] = []
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._cancel_events: dict[str, threading.Event] = {}
        self._active_procs: dict[str, subprocess.Popen] = {}
        self._lock = threading.Lock()
        self._running = False

    async def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._running = True
        settings = self.db.get_settings()
        worker_count = max(1, min(6, int(settings.get("max_concurrent", 3))))
        for i in range(worker_count):
            self._workers.append(asyncio.create_task(self._worker_loop(i)))

    async def stop(self) -> None:
        self._running = False
        with self._lock:
            for ev in self._cancel_events.values():
                ev.set()
            for proc in self._active_procs.values():
                try:
                    proc.terminate()
                except Exception:
                    pass
        for w in self._workers:
            w.cancel()
        self._workers.clear()

    async def subscribe(self) -> AsyncGenerator[dict[str, Any], None]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=200)
        self._subscribers.add(q)
        try:
            yield {"event": "snapshot", "jobs": self.db.list_jobs()}
            while True:
                msg = await q.get()
                yield msg
        finally:
            self._subscribers.discard(q)

    def _emit_threadsafe(self, payload: dict[str, Any]) -> None:
        if not self._loop or self._loop.is_closed():
            return
        self._loop.call_soon_threadsafe(self._broadcast_now, payload)

    def _broadcast_now(self, payload: dict[str, Any]) -> None:
        for q in list(self._subscribers):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(payload)
                except Exception:
                    pass

    def enqueue(self, payload: dict[str, Any]) -> dict[str, Any]:
        clean_url = validate_public_url(payload["url"])
        referer_url = (payload.get("referer") or "").strip()
        # YouTube's googlevideo.com URLs are split video-only/audio-only streams; use the YouTube page URL so audio merges
        if _is_youtube_split_stream(clean_url) and referer_url and _is_youtube_url(referer_url):
            try:
                clean_url = validate_public_url(referer_url)
            except SecurityError:
                pass
        settings = self.db.get_settings()
        job_id = uuid.uuid4().hex[:12]
        preset = payload.get("preset") or settings.get("default_preset", "best_mkv")
        engine = payload.get("engine") or "auto"
        options = {
            "allow_playlist": bool(payload.get("allow_playlist", False)),
            "playlist_items": (payload.get("playlist_items") or "").strip(),
            "clip_start": (payload.get("clip_start") or "").strip(),
            "clip_end": (payload.get("clip_end") or "").strip(),
            "embed_subtitles": payload.get("embed_subtitles", settings.get("embed_subtitles", False)),
            "subtitle_langs": payload.get("subtitle_langs") or settings.get("subtitle_langs", "en"),
            "embed_thumbnail": payload.get("embed_thumbnail", settings.get("embed_thumbnail", True)),
            "embed_metadata": payload.get("embed_metadata", settings.get("embed_metadata", True)),
            "sponsorblock": payload.get("sponsorblock", settings.get("sponsorblock", False)),
            "cookies_browser": payload.get("cookies_browser", settings.get("cookies_browser", "")),
            "referer": (payload.get("referer") or "").strip(),
            "origin": (payload.get("origin") or "").strip(),
            "user_agent": (payload.get("user_agent") or "").strip(),
            "custom_title": (payload.get("title") or "").strip(),
        }

        job = self.db.create_job(
            {
                "id": job_id,
                "url": clean_url,
                "engine": engine,
                "status": "queued",
                "title": options["custom_title"] or clean_url,
                "thumbnail": payload.get("thumbnail") or "",
                "extractor": payload.get("extractor") or "",
                "duration": payload.get("duration"),
                "preset": preset,
                "format_id": (payload.get("format_id") or "").strip(),
                "status_detail": "Waiting in queue...",
                "options": options,
            }
        )
        self._cancel_events[job_id] = threading.Event()
        self._broadcast_now({"event": "job_update", "job": job})
        self._queue.put_nowait(job_id)
        return job

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        job = self.db.get_job(job_id)
        if not job:
            return None
        ev = self._cancel_events.get(job_id)
        if ev:
            ev.set()
        with self._lock:
            proc = self._active_procs.get(job_id)
            if proc and proc.poll() is None:
                try:
                    proc.terminate()
                except Exception:
                    pass
        if job["status"] == "queued":
            updated = self.db.update_job(job_id, status="cancelled", status_detail="Cancelled by user")
            if updated:
                self._broadcast_now({"event": "job_update", "job": updated})
            return updated
        updated = self.db.update_job(job_id, status_detail="Cancelling...")
        if updated:
            self._broadcast_now({"event": "job_update", "job": updated})
        return updated

    def retry(self, job_id: str) -> dict[str, Any] | None:
        job = self.db.get_job(job_id)
        if not job:
            return None
        self._cancel_events[job_id] = threading.Event()
        updated = self.db.update_job(
            job_id,
            status="queued",
            progress=0.0,
            speed=None,
            eta=None,
            error="",
            status_detail="Re-queued for download...",
            completed_at=None,
        )
        if updated:
            self._broadcast_now({"event": "job_update", "job": updated})
            self._queue.put_nowait(job_id)
        return updated

    def delete(self, job_id: str, delete_file: bool = False) -> bool:
        job = self.db.get_job(job_id)
        if not job:
            return False
        self.cancel(job_id)
        if delete_file and job.get("filepath"):
            try:
                p = Path(job["filepath"])
                if p.exists() and p.is_file():
                    p.unlink()
            except OSError:
                pass
        ok = self.db.delete_job(job_id)
        if ok:
            self._broadcast_now({"event": "job_deleted", "job_id": job_id})
        return ok

    def clear_finished(self) -> int:
        count = self.db.clear_finished_jobs()
        self._broadcast_now({"event": "snapshot", "jobs": self.db.list_jobs()})
        return count

    async def _worker_loop(self, worker_idx: int) -> None:
        while self._running:
            job_id = await self._queue.get()
            try:
                job = self.db.get_job(job_id)
                if not job or job["status"] == "cancelled":
                    continue
                ev = self._cancel_events.setdefault(job_id, threading.Event())
                if ev.is_set():
                    updated = self.db.update_job(job_id, status="cancelled", status_detail="Cancelled")
                    if updated:
                        self._broadcast_now({"event": "job_update", "job": updated})
                    continue
                await asyncio.to_thread(self._execute_job, job_id, ev)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                updated = self.db.update_job(
                    job_id,
                    status="failed",
                    error=format_user_error(str(exc)),
                    status_detail="Download failed",
                )
                if updated:
                    self._broadcast_now({"event": "job_update", "job": updated})
            finally:
                self._cancel_events.pop(job_id, None)
                with self._lock:
                    self._active_procs.pop(job_id, None)
                self._queue.task_done()

    def _update_and_emit(self, job_id: str, **fields: Any) -> dict[str, Any] | None:
        updated = self.db.update_job(job_id, **fields)
        if updated:
            self._emit_threadsafe({"event": "job_update", "job": updated})
        return updated

    def _resolve_output_dir(self, settings: dict[str, Any], extractor_name: str = "") -> Path:
        base = Path(settings.get("download_dir") or (BASE_DIR / "downloads")).expanduser().resolve()
        if settings.get("subfolder_by_site") and extractor_name:
            sub = _sanitize_filename(extractor_name, "Other")
            base = base / sub
        base.mkdir(parents=True, exist_ok=True)
        return base

    def _execute_job(self, job_id: str, cancel_ev: threading.Event) -> None:
        job = self.db.get_job(job_id)
        if not job:
            return
        settings = self.db.get_settings()
        engine = job.get("engine", "auto")
        url = job["url"]

        if engine == "ffmpeg":
            self._run_ffmpeg_direct(job, settings, cancel_ev)
            return
        if engine == "gallery_dl":
            self._run_gallery_dl(job, settings, cancel_ev)
            return
        if engine == "browser":
            self._run_browser_sniff_download(job, settings, cancel_ev)
            return

        # Auto or yt-dlp: try yt-dlp first
        try:
            self._run_yt_dlp(job, settings, cancel_ev)
        except DownloadCancelled:
            self._update_and_emit(job_id, status="cancelled", status_detail="Cancelled by user")
        except Exception as exc:
            err_msg = format_user_error(str(exc))
            if cancel_ev.is_set():
                self._update_and_emit(job_id, status="cancelled", status_detail="Cancelled by user")
                return

            # If YouTube explicitly asked for sign-in / bot check, don't misreport it via generic page scan
            if _is_youtube_url(url) and _is_youtube_bot_error(err_msg):
                self._update_and_emit(
                    job_id,
                    status="failed",
                    error=(
                        "YouTube blocked this cloud server IP ('Sign in to confirm you're not a bot'). "
                        "Upload a cookies.txt file once in Settings → Authentication, or connect to your local ./start.sh server."
                    ),
                    status_detail="YouTube cloud IP check",
                )
                return

            # In auto mode, gracefully fall back across Direct FFmpeg -> gallery-dl -> Deep Page Media Scan
            if engine == "auto" and "protected by DRM" not in err_msg and not _is_youtube_url(url):
                path_lower = urlparse(url).path.lower()
                if path_lower.endswith(DIRECT_STREAM_EXTS):
                    self._update_and_emit(job_id, status_detail="Switching to FFmpeg direct stream engine...")
                    self._run_ffmpeg_direct(job, settings, cancel_ev)
                    return
                if _gallery_dl_supports(url):
                    self._update_and_emit(job_id, status_detail="Switching to gallery-dl engine...")
                    self._run_gallery_dl(job, settings, cancel_ev)
                    return

                # Automatic Deep Page Media Scan fallback for unsupported sites
                self._update_and_emit(job_id, status="inspecting", status_detail="Scanning webpage & iframes for video streams...")
                scan_result = None
                try:
                    scan_result = scan_page_media(url, _extract_custom_headers(job.get("options") or {}))
                except Exception:
                    scan_result = None

                if scan_result and scan_result.get("candidates"):
                    candidates = scan_result["candidates"]
                    page_title = scan_result.get("page_title") or job.get("title") or url
                    page_thumb = scan_result.get("thumbnail") or job.get("thumbnail") or ""
                    self._update_and_emit(
                        job_id,
                        title=page_title,
                        thumbnail=page_thumb,
                        extractor="Deep Page Scanner",
                        status_detail=f"Found {len(candidates)} stream(s), downloading...",
                    )
                    for cand in candidates[:3]:
                        if cancel_ev.is_set():
                            self._update_and_emit(job_id, status="cancelled", status_detail="Cancelled by user")
                            return
                        cand_job = dict(job)
                        cand_job["url"] = cand["url"]
                        cand_opts = dict(job.get("options") or {})
                        cand_opts["referer"] = cand.get("referer") or url
                        cand_opts["custom_title"] = page_title
                        cand_job["options"] = cand_opts
                        try:
                            if cand["type"] in ("hls", "dash", "video", "audio"):
                                try:
                                    self._run_yt_dlp(cand_job, settings, cancel_ev)
                                    return
                                except DownloadCancelled:
                                    raise
                                except Exception:
                                    self._run_ffmpeg_direct(cand_job, settings, cancel_ev)
                                    return
                            else:
                                self._run_yt_dlp(cand_job, settings, cancel_ev)
                                return
                        except DownloadCancelled:
                            self._update_and_emit(job_id, status="cancelled", status_detail="Cancelled by user")
                            return
                        except Exception as cand_exc:
                            err_msg = format_user_error(str(cand_exc))
                            continue

                # Automatic Headless Browser (Playwright) fallback if static HTML scan found nothing
                if (not scan_result or not scan_result.get("antibot_blocked")) and is_playwright_available():
                    try:
                        if self._try_browser_sniff_download(job, settings, cancel_ev):
                            return
                    except DownloadCancelled:
                        self._update_and_emit(job_id, status="cancelled", status_detail="Cancelled by user")
                        return
                    except Exception as b_exc:
                        err_msg = format_user_error(str(b_exc))

                if scan_result and scan_result.get("antibot_blocked"):
                    err_msg = (
                        "Site requires a browser anti-bot check — play the video in your browser and "
                        "use the DownVid Companion Extension ('sites' tab) to save its stream."
                    )
                elif "unsupported url" in err_msg.lower():
                    err_msg = (
                        "No downloadable stream was detected automatically (the page may require interaction, login, "
                        "or browser verification). Play the video in your browser and click the DownVid Companion "
                        "Extension ('sites' tab) to capture its stream in 1 click."
                    )

            self._update_and_emit(job_id, status="failed", error=err_msg, status_detail="Failed")

    def _run_browser_sniff_download(self, job: dict[str, Any], settings: dict[str, Any], cancel_ev: threading.Event) -> None:
        try:
            ok = self._try_browser_sniff_download(job, settings, cancel_ev)
            if not ok:
                self._update_and_emit(
                    job["id"],
                    status="failed",
                    error="No downloadable media stream was detected in the headless browser.",
                    status_detail="Failed",
                )
        except DownloadCancelled:
            self._update_and_emit(job["id"], status="cancelled", status_detail="Cancelled by user")
        except Exception as exc:
            self._update_and_emit(
                job["id"],
                status="failed",
                error=format_user_error(str(exc)),
                status_detail="Failed",
            )

    def _try_browser_sniff_download(self, job: dict[str, Any], settings: dict[str, Any], cancel_ev: threading.Event) -> bool:
        job_id = job["id"]
        url = job["url"]
        self._update_and_emit(
            job_id,
            status="inspecting",
            status_detail="Rendering page in headless browser to detect JS streams...",
        )
        bs = sniff_js_page_media(url, _extract_custom_headers(job.get("options") or {}))
        if bs.get("drm_detected"):
            raise RuntimeError("This video is DRM protected")
        if bs.get("antibot_blocked"):
            raise RuntimeError(
                "Site requires a browser anti-bot check — play the video in your browser and "
                "use the DownVid Companion Extension ('sites' tab) to save its stream."
            )
        candidates = bs.get("candidates") or []
        if not candidates:
            return False

        page_title = bs.get("page_title") or job.get("title") or url
        page_thumb = bs.get("thumbnail") or job.get("thumbnail") or ""
        self._update_and_emit(
            job_id,
            title=page_title,
            thumbnail=page_thumb,
            extractor="Headless Browser (Playwright)",
            status_detail=f"Captured {len(candidates)} JS stream(s), downloading...",
        )

        last_err: Exception | None = None
        for cand in candidates[:3]:
            if cancel_ev.is_set():
                raise DownloadCancelled("Cancelled by user")
            cand_job = dict(job)
            cand_job["url"] = cand["url"]
            cand_opts = dict(job.get("options") or {})
            cand_opts["referer"] = cand.get("referer") or url
            if cand.get("origin"):
                cand_opts["origin"] = cand["origin"]
            if cand.get("user_agent"):
                cand_opts["user_agent"] = cand["user_agent"]
            cand_opts["custom_title"] = page_title
            cand_job["options"] = cand_opts
            try:
                try:
                    self._run_yt_dlp(cand_job, settings, cancel_ev)
                    return True
                except DownloadCancelled:
                    raise
                except Exception:
                    self._run_ffmpeg_direct(cand_job, settings, cancel_ev)
                    return True
            except DownloadCancelled:
                raise
            except Exception as exc:
                last_err = exc
                continue

        if last_err:
            raise RuntimeError(str(last_err))
        return False

    def _run_yt_dlp(self, job: dict[str, Any], settings: dict[str, Any], cancel_ev: threading.Event) -> None:
        job_id = job["id"]
        options = job.get("options") or {}
        preset_key = job.get("preset") or "best_mkv"
        preset = PRESETS.get(preset_key, PRESETS["best_mkv"])
        format_id = (job.get("format_id") or "").strip()

        self._update_and_emit(job_id, status="inspecting", status_detail="Fetching media metadata...")

        out_dir = self._resolve_output_dir(settings, job.get("extractor") or "")
        template = settings.get("filename_template") or "%(title).180B [%(id)s].%(ext)s"
        ydl_opts = _build_common_ydl_opts(settings, options)

        postprocessors: list[dict[str, Any]] = []

        if format_id:
            # If user picked a video-only format_id, combine with bestaudio unless it already has '+'
            ydl_opts["format"] = format_id
            ydl_opts["merge_output_format"] = "mp4"
        elif preset.get("audio_only"):
            ydl_opts["format"] = preset["format"]
            postprocessors.append(
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": preset["audio_codec"],
                    "preferredquality": preset.get("audio_quality", "0"),
                }
            )
        else:
            ydl_opts["format"] = preset["format"]
            if preset.get("merge_output_format"):
                ydl_opts["merge_output_format"] = preset["merge_output_format"]

        # Optional post-processors
        if options.get("embed_metadata"):
            postprocessors.append({"key": "FFmpegMetadata", "add_metadata": True})

        if options.get("embed_thumbnail") and preset.get("audio_codec") != "wav":
            ydl_opts["writethumbnail"] = True
            postprocessors.append({"key": "EmbedThumbnail"})

        if options.get("embed_subtitles") and not preset.get("audio_only"):
            langs = [x.strip() for x in str(options.get("subtitle_langs") or "en").split(",") if x.strip()]
            ydl_opts["writesubtitles"] = True
            ydl_opts["writeautomaticsub"] = True
            ydl_opts["subtitleslangs"] = langs or ["en"]
            postprocessors.append({"key": "FFmpegEmbedSubtitle"})

        if options.get("sponsorblock"):
            postprocessors.append(
                {
                    "key": "SponsorBlock",
                    "categories": ["sponsor", "selfpromo", "interaction"],
                }
            )
            postprocessors.append(
                {
                    "key": "ModifyChapters",
                    "remove_sponsor_segments": ["sponsor", "selfpromo"],
                }
            )

        if postprocessors:
            ydl_opts["postprocessors"] = postprocessors

        # Playlist options
        if options.get("allow_playlist"):
            ydl_opts["noplaylist"] = False
            if options.get("playlist_items"):
                ydl_opts["playlist_items"] = options["playlist_items"]
        else:
            ydl_opts["noplaylist"] = True

        # Clip trimming
        start_s = _parse_timestamp_seconds(options.get("clip_start", ""))
        end_s = _parse_timestamp_seconds(options.get("clip_end", ""))
        if start_s is not None or end_s is not None:
            def _clip_range(info_dict, ydl):
                dur = info_dict.get("duration") or 10**9
                return [{"start_time": start_s or 0.0, "end_time": end_s if end_s is not None else dur}]

            ydl_opts["download_ranges"] = _clip_range
            ydl_opts["force_keyframes_at_cuts"] = True

        ydl_opts["outtmpl"] = str(out_dir / template)
        ydl_opts["windowsfilenames"] = True

        final_files: list[str] = []
        last_emit = {"t": 0.0}
        meta_synced = {"done": False}

        def _sync_meta_from_info(info_dict: dict[str, Any]) -> None:
            if meta_synced["done"] or not info_dict:
                return
            meta_synced["done"] = True
            self._update_and_emit(
                job_id,
                title=info_dict.get("title") or job.get("title") or job["url"],
                extractor=info_dict.get("extractor_key") or info_dict.get("extractor") or "yt-dlp",
                thumbnail=info_dict.get("thumbnail") or job.get("thumbnail") or "",
                duration=info_dict.get("duration") or job.get("duration"),
            )

        def progress_hook(d: dict[str, Any]) -> None:
            if cancel_ev.is_set():
                raise DownloadCancelled("Cancelled by user")
            _sync_meta_from_info(d.get("info_dict") or {})
            status = d.get("status")
            now = time.time()
            if status == "downloading":
                if now - last_emit["t"] < 0.35:
                    return
                last_emit["t"] = now
                downloaded = d.get("downloaded_bytes") or 0
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                pct = (downloaded / total * 100.0) if total > 0 else 0.0
                if not total and d.get("fragment_count"):
                    pct = ((d.get("fragment_index") or 0) / d["fragment_count"]) * 100.0
                self._update_and_emit(
                    job_id,
                    status="downloading",
                    progress=round(min(pct, 99.5), 1),
                    speed=d.get("speed"),
                    eta=d.get("eta"),
                    downloaded_bytes=downloaded,
                    total_bytes=total or None,
                    status_detail="Downloading media...",
                )
            elif status == "finished":
                fname = d.get("filename")
                if fname:
                    final_files.append(fname)
                self._update_and_emit(
                    job_id,
                    status="merging",
                    progress=99.5,
                    speed=None,
                    eta=0,
                    status_detail="Processing & merging with FFmpeg...",
                )

        def postprocessor_hook(d: dict[str, Any]) -> None:
            if cancel_ev.is_set():
                raise DownloadCancelled("Cancelled by user")
            if d.get("status") == "finished":
                info_dict = d.get("info_dict") or {}
                fp = info_dict.get("filepath")
                if fp:
                    final_files.append(fp)

        ydl_opts["progress_hooks"] = [progress_hook]
        ydl_opts["postprocessor_hooks"] = [postprocessor_hook]

        if settings.get("subfolder_by_site"):
            ydl_opts["outtmpl"] = str(out_dir / "%(extractor_key)s" / template)

        target_url = _normalize_media_url(job["url"], allow_playlist=bool(options.get("allow_playlist")))
        result_info = None
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                    if attempt == 1:
                        # On 403 or YouTube bot-check retry: clear cache and try alternate player clients
                        try:
                            ydl.cache.remove()
                        except Exception:
                            pass
                        ydl_opts_retry = dict(ydl_opts)
                        ydl_opts_retry["overwrites"] = True
                        ydl_opts_retry["continuedl"] = False
                        if _is_youtube_url(target_url) and _is_youtube_bot_error(str(last_exc or "")):
                            ydl_opts_retry["extractor_args"] = {
                                "youtube": {"player_client": ["ios", "android_vr", "tv_embedded"], "skip": ["webpage"]}
                            }
                            detail = "Retrying YouTube via Innertube API client..."
                        else:
                            detail = "Retrying with fresh session..."
                        self._update_and_emit(
                            job_id,
                            status="downloading",
                            progress=0.0,
                            status_detail=detail,
                        )
                        with yt_dlp.YoutubeDL(ydl_opts_retry) as ydl2:
                            result_info = ydl2.extract_info(target_url, download=True)
                    else:
                        result_info = ydl.extract_info(target_url, download=True)
                last_exc = None
                break
            except DownloadCancelled:
                raise
            except Exception as exc:
                last_exc = exc
                err_str = str(exc)
                should_retry = ("403" in err_str) or (_is_youtube_url(target_url) and _is_youtube_bot_error(err_str))
                if attempt == 0 and should_retry and not cancel_ev.is_set():
                    continue
                raise

        if last_exc is not None:
            raise last_exc
        if result_info:
            _sync_meta_from_info(result_info)

        # Locate final output path
        resolved_path: Path | None = None
        if result_info:
            req = result_info.get("requested_downloads") or []
            if req and req[0].get("filepath"):
                cand = Path(req[0]["filepath"])
                if cand.exists():
                    resolved_path = cand
            elif result_info.get("_filename"):
                cand = Path(result_info["_filename"])
                if cand.exists():
                    resolved_path = cand

        if not resolved_path:
            for fp in reversed(final_files):
                cand = Path(fp)
                if cand.exists():
                    resolved_path = cand
                    break

        if resolved_path and resolved_path.suffix.lower() == ".mp4" and not preset.get("audio_only"):
            self._update_and_emit(job_id, status="merging", progress=99.8, status_detail="Ensuring compatible MP4 audio...")
            _ensure_mp4_compatible_audio(resolved_path)

        filesize = resolved_path.stat().st_size if (resolved_path and resolved_path.exists()) else None
        self._update_and_emit(
            job_id,
            status="completed",
            progress=100.0,
            speed=None,
            eta=0,
            filename=resolved_path.name if resolved_path else "",
            filepath=str(resolved_path) if resolved_path else "",
            filesize=filesize,
            status_detail="Saved to computer",
            completed_at=time.time(),
        )

    def _run_ffmpeg_direct(self, job: dict[str, Any], settings: dict[str, Any], cancel_ev: threading.Event) -> None:
        job_id = job["id"]
        url = job["url"]
        options = job.get("options") or {}
        preset_key = job.get("preset") or "best_mkv"
        preset = PRESETS.get(preset_key, PRESETS["best_mkv"])
        out_dir = self._resolve_output_dir(settings, "DirectStreams")

        base_name = _sanitize_filename(options.get("custom_title") or Path(urlparse(url).path).stem or f"stream_{job_id}")
        ext = preset.get("audio_codec", "mp4") if preset.get("audio_only") else (preset.get("merge_output_format") or "mp4")
        out_path = out_dir / f"{base_name}_{job_id[:6]}.{ext}"

        def _build_ffmpeg_cmd(include_origin: bool) -> list[str]:
            c = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-progress", "pipe:1"]
            is_hls = classify_media_url(url) == "hls" or ".m3u8" in url.lower()
            if is_hls:
                c.extend(["-protocol_whitelist", "file,http,https,tcp,tls,crypto"])
                c.extend(_detect_ffmpeg_hls_flags())

            target_parsed = urlparse(url)
            headers_lines: list[str] = []
            if options.get("referer"):
                ref = str(options["referer"]).strip()
                headers_lines.append(f"Referer: {ref}")
                if include_origin and not options.get("origin"):
                    rp = urlparse(ref)
                    # Only synthesize Origin for cross-origin requests (browsers omit Origin on same-origin GETs)
                    if rp.scheme and rp.netloc and rp.netloc.lower() != (target_parsed.netloc or "").lower():
                        headers_lines.append(f"Origin: {rp.scheme}://{rp.netloc}")
            if include_origin and options.get("origin"):
                headers_lines.append(f"Origin: {str(options['origin']).strip()}")
            if options.get("user_agent"):
                c.extend(["-user_agent", str(options["user_agent"])])
            if headers_lines:
                c.extend(["-headers", "\r\n".join(headers_lines) + "\r\n"])

            start_s = _parse_timestamp_seconds(options.get("clip_start", ""))
            end_s = _parse_timestamp_seconds(options.get("clip_end", ""))
            if start_s is not None:
                c.extend(["-ss", str(start_s)])
            if end_s is not None:
                c.extend(["-to", str(end_s)])

            c.extend(["-i", url])

            if preset.get("audio_only"):
                c.extend(["-vn"])
                if preset.get("audio_codec") == "mp3":
                    c.extend(["-c:a", "libmp3lame", "-b:a", "320k"])
                elif preset.get("audio_codec") == "flac":
                    c.extend(["-c:a", "flac"])
                elif preset.get("audio_codec") == "opus":
                    c.extend(["-c:a", "libopus", "-b:a", "192k"])
                else:
                    c.extend(["-c:a", "aac", "-b:a", "256k"])
            else:
                c.extend(["-c", "copy"])
                if ext == "mp4":
                    c.extend(["-movflags", "+faststart"])

            c.append(str(out_path))
            return c

        self._update_and_emit(
            job_id,
            title=base_name,
            extractor="FFmpeg Direct Stream",
            status="downloading",
            status_detail="Downloading & remuxing stream via FFmpeg...",
        )

        stderr_text = ""
        ret = 1
        for attempt, include_origin in enumerate((True, False)):
            if attempt == 1:
                self._update_and_emit(job_id, status_detail="Retrying stream without Origin header...")
            proc = subprocess.Popen(_build_ffmpeg_cmd(include_origin), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            with self._lock:
                self._active_procs[job_id] = proc

            total_bytes = 0
            last_emit = 0.0
            assert proc.stdout is not None
            for line in proc.stdout:
                if cancel_ev.is_set():
                    proc.terminate()
                    break
                line = line.strip()
                if line.startswith("total_size="):
                    try:
                        total_bytes = int(line.split("=", 1)[1])
                    except ValueError:
                        pass
                elif line.startswith("out_time=") and time.time() - last_emit > 0.5:
                    last_emit = time.time()
                    ts = line.split("=", 1)[1].split(".")[0]
                    self._update_and_emit(
                        job_id,
                        status="downloading",
                        downloaded_bytes=total_bytes or None,
                        status_detail=f"Streaming via FFmpeg ({ts})...",
                    )

            stderr_text = proc.stderr.read() if proc.stderr else ""
            ret = proc.wait()

            if cancel_ev.is_set() or (ret == 0 and out_path.exists()):
                break
            if "403" not in stderr_text:
                break

        if cancel_ev.is_set():
            if out_path.exists():
                out_path.unlink(missing_ok=True)
            self._update_and_emit(job_id, status="cancelled", status_detail="Cancelled by user")
            return

        if ret != 0 or not out_path.exists():
            if "403" in stderr_text:
                raise RuntimeError(
                    "Stream returned HTTP 403 Forbidden (the signed stream URL may have expired or requires the original browser session). "
                    "Reload the video page and capture a fresh stream link."
                )
            raise RuntimeError(stderr_text.strip() or f"FFmpeg exited with code {ret}")

        self._update_and_emit(
            job_id,
            status="completed",
            progress=100.0,
            filename=out_path.name,
            filepath=str(out_path),
            filesize=out_path.stat().st_size,
            status_detail="Saved to computer",
            completed_at=time.time(),
        )

    def _run_gallery_dl(self, job: dict[str, Any], settings: dict[str, Any], cancel_ev: threading.Event) -> None:
        job_id = job["id"]
        gdl = _gallery_dl_bin()
        if not gdl:
            raise RuntimeError("gallery-dl is not installed in this environment.")

        out_dir = self._resolve_output_dir(settings, "Gallery")
        cmd = [gdl, "-D", str(out_dir)]
        if COOKIES_FILE.exists() and COOKIES_FILE.stat().st_size > 0:
            cmd.extend(["--cookies", str(COOKIES_FILE)])
        elif settings.get("cookies_browser"):
            cmd.extend(["--cookies-from-browser", str(settings["cookies_browser"])])
        cmd.append(job["url"])

        self._update_and_emit(
            job_id,
            extractor="gallery-dl",
            status="downloading",
            status_detail="Downloading via gallery-dl...",
        )

        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        with self._lock:
            self._active_procs[job_id] = proc

        downloaded_paths: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            if cancel_ev.is_set():
                proc.terminate()
                break
            cleaned = line.strip().lstrip("# ").strip()
            if cleaned and Path(cleaned).exists():
                downloaded_paths.append(cleaned)
                self._update_and_emit(
                    job_id,
                    status="downloading",
                    status_detail=f"Downloaded {len(downloaded_paths)} file(s)...",
                )

        stderr_text = proc.stderr.read() if proc.stderr else ""
        ret = proc.wait()

        if cancel_ev.is_set():
            self._update_and_emit(job_id, status="cancelled", status_detail="Cancelled by user")
            return
        if ret != 0 and not downloaded_paths:
            raise RuntimeError(stderr_text.strip() or f"gallery-dl exited with code {ret}")

        last_file = Path(downloaded_paths[-1]) if downloaded_paths else None
        self._update_and_emit(
            job_id,
            title=last_file.name if last_file else job["url"],
            status="completed",
            progress=100.0,
            filename=last_file.name if last_file else f"{len(downloaded_paths)} files",
            filepath=str(last_file) if last_file else str(out_dir),
            filesize=last_file.stat().st_size if (last_file and last_file.exists()) else None,
            status_detail=f"Saved {len(downloaded_paths) or 1} item(s) to computer",
            completed_at=time.time(),
        )
