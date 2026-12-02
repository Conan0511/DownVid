from __future__ import annotations

import json
import re
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from .security import SecurityError, validate_public_url

MEDIA_URL_REGEX = re.compile(
    r"""(?:https?:)?//[^\s"'<>\\`]+?\.(?:m3u8|mpd|mp4|webm|mov|m4v|mp3|m4a|opus|ogg|flac)(?:\?[^\s"'<>\\`]*)?""",
    re.IGNORECASE,
)

# Catches common HTML5/JS player configs (JWPlayer, Video.js, FluidPlayer, Plyr, HLS.js)
# with either quoted or unquoted property names, plus .loadSource(...) / .src(...) calls
PLAYER_STREAM_REGEX = re.compile(
    r"""(?:(?:["']?(?:file|src|source|hls|hlsUrl|streamUrl|manifest|playlist|video_url|videoUrl|mediaUrl|contentUrl)["']?\s*[:=]\s*)|(?:(?:loadSource|src)\s*\(\s*))["']((?:https?:)?//[^\s"'<>\\`]+|/[^\s"'<>\\`]+?\.(?:m3u8|mpd|mp4|webm|mov|m4v)(?:\?[^\s"'<>\\`]*)?)["']""",
    re.IGNORECASE,
)

EMBED_DOMAINS = (
    "youtube.com",
    "youtu.be",
    "vimeo.com",
    "player.vimeo.com",
    "dailymotion.com",
    "loom.com",
    "streamable.com",
    "wistia.net",
    "fast.wistia.net",
    "twitch.tv",
    "player.twitch.tv",
    "rumble.com",
    "tiktok.com",
    "bilibili.com",
    "soundcloud.com",
    "redditmedia.com",
    "v.redd.it",
)

IGNORED_IFRAME_DOMAINS = (
    "google.com",
    "doubleclick.net",
    "googlesyndication.com",
    "googletagmanager.com",
    "facebook.com",
    "platform.twitter.com",
    "disqus.com",
    "recaptcha.net",
    "hcaptcha.com",
    "challenges.cloudflare.com",
)

ANTIBOT_MARKERS = (
    "cf-turnstile",
    "challenges.cloudflare.com",
    "just a moment...",
    "attention required! | cloudflare",
    "verify you are human",
    "g-recaptcha",
    "h-captcha",
    "ddos-guard",
)

STATIC_ASSET_EXTS = (
    ".js",
    ".css",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".svg",
    ".woff",
    ".woff2",
    ".ttf",
    ".ico",
    ".json",
)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


def classify_media_url(url: str) -> str:
    parsed = urlparse(url)
    path = parsed.path.lower()
    full_lower = url.lower()
    if path.endswith(".m3u8") or ".m3u8" in full_lower or "m3u8" in parsed.query.lower():
        return "hls"
    if path.endswith(".mpd") or ".mpd" in full_lower:
        return "dash"
    if path.endswith((".mp3", ".m4a", ".opus", ".ogg", ".flac", ".wav")):
        return "audio"
    if path.endswith((".mp4", ".webm", ".mov", ".m4v", ".mkv")):
        return "video"
    return "embed"


def _is_antibot_page(status_code: int, html: str) -> bool:
    lower = html[:30_000].lower()
    if status_code in (403, 429, 503) and any(m in lower for m in ANTIBOT_MARKERS):
        return True
    if "<title>just a moment...</title>" in lower:
        return True
    return False


def _scan_html_document(
    html: str,
    final_url: str,
    seen: set[str],
    candidates: list[dict[str, Any]],
    *,
    source_prefix: str = "",
) -> tuple[str, str, list[str]]:
    """Parse one HTML document and append discovered media candidates; returns (title, thumbnail, iframe_urls)."""
    soup = BeautifulSoup(html, "html.parser")
    page_title = ""
    if soup.title and soup.title.string:
        page_title = soup.title.string.strip()
    og_title = soup.find("meta", attrs={"property": "og:title"})
    if og_title and og_title.get("content"):
        page_title = og_title["content"].strip()

    thumbnail = ""
    og_image = soup.find("meta", attrs={"property": "og:image"})
    if og_image and og_image.get("content"):
        thumbnail = urljoin(final_url, og_image["content"].strip())

    def add_candidate(raw_url: str, source: str, label: str = "", force_type: str | None = None) -> None:
        if not raw_url:
            return
        raw_url = raw_url.strip().replace("\\/", "/").replace("\\u002F", "/").replace("\\u0026", "&")
        if raw_url.startswith(("blob:", "data:", "javascript:", "#")):
            return
        abs_url = urljoin(final_url, raw_url)
        if abs_url in seen:
            return
        try:
            validate_public_url(abs_url)
        except SecurityError:
            return
        seen.add(abs_url)
        mtype = force_type or classify_media_url(abs_url)
        full_src = f"{source_prefix}{source}" if source_prefix else source
        candidates.append(
            {
                "url": abs_url,
                "type": mtype,
                "source": full_src,
                "label": label or f"{mtype.upper()} ({full_src})",
                "referer": final_url,
            }
        )

    # 1. <video> and <audio> tags + nested <source> + common data-* player attributes
    for tag in soup.find_all(["video", "audio"]):
        tname = tag.name
        for attr in ("src", "data-src", "data-lazy-src", "data-video", "data-video-url", "data-hls", "data-stream"):
            if tag.get(attr):
                hint = "audio" if tname == "audio" else (classify_media_url(tag[attr]) if classify_media_url(tag[attr]) != "embed" else "video")
                add_candidate(tag[attr], f"<{tname} {attr}>", f"HTML5 {tname.upper()}", hint)
        for src in tag.find_all("source"):
            raw = src.get("src") or src.get("data-src") or src.get("data-lazy-src")
            if raw:
                stype = (src.get("type") or "").lower()
                hint = None
                if "mpegurl" in stype:
                    hint = "hls"
                elif "dash" in stype:
                    hint = "dash"
                elif tname == "audio" or stype.startswith("audio/"):
                    hint = "audio"
                elif tname == "video" or stype.startswith("video/"):
                    hint = classify_media_url(raw)
                    if hint == "embed":
                        hint = "video"
                add_candidate(raw, f"<{tname}><source>", stype or f"HTML5 {tname.upper()}", hint)

    # 2. Elements with data-video-url / data-hls / data-mp4 / data-stream-url attributes
    for attr in ("data-hls", "data-video-url", "data-stream-url", "data-mp4", "data-file"):
        for el in soup.find_all(attrs={attr: True}):
            if el.get(attr):
                add_candidate(el[attr], f"attr:{attr}", f"Player {attr}")

    # 3. OpenGraph / Twitter media meta tags
    for meta_key in ("og:video", "og:video:url", "og:video:secure_url", "twitter:player:stream"):
        for tag in soup.find_all("meta", attrs={"property": meta_key}) + soup.find_all("meta", attrs={"name": meta_key}):
            if tag.get("content"):
                add_candidate(tag["content"], f"meta:{meta_key}", f"Meta {meta_key}")

    # 4. JSON-LD VideoObject / AudioObject
    for script in soup.find_all("script", attrs={"type": "application/ld+json"}):
        raw_json = script.string or script.get_text() or ""
        if not raw_json.strip():
            continue
        try:
            parsed = json.loads(raw_json)
        except json.JSONDecodeError:
            continue
        _extract_jsonld(parsed, add_candidate)

    # 5. Embedded iframes (including lazy-loaded data-src / data-lazy-src / data-litespeed-src)
    iframe_urls: list[str] = []
    for iframe in soup.find_all("iframe"):
        src = (
            iframe.get("src")
            or iframe.get("data-src")
            or iframe.get("data-lazy-src")
            or iframe.get("data-litespeed-src")
            or iframe.get("data-embed-src")
            or ""
        )
        if not src or src.startswith(("about:", "javascript:", "data:")):
            continue
        abs_src = urljoin(final_url, src.strip())
        host = (urlparse(abs_src).hostname or "").lower()
        if not host:
            continue
        if any(host == d or host.endswith("." + d) for d in IGNORED_IFRAME_DOMAINS):
            continue
        if any(host == d or host.endswith("." + d) for d in EMBED_DOMAINS):
            add_candidate(abs_src, "<iframe>", f"Embedded player ({host})", "embed")
        elif abs_src not in iframe_urls:
            iframe_urls.append(abs_src)

    # 6. Regex scan across HTML/inline scripts for .m3u8 / .mpd / .mp4 / .webm URLs (including // protocol-relative)
    unescaped_html = html.replace("\\/", "/").replace("\\u002F", "/").replace("\\u0026", "&")
    for match in MEDIA_URL_REGEX.finditer(unescaped_html):
        found = match.group(0).rstrip(".,;)]}")
        add_candidate(found, "page_script", f"Detected {classify_media_url(found).upper()} stream")

    # 7. Player config key & JS method regex (supports quoted & unquoted keys, relative & absolute URLs)
    for match in PLAYER_STREAM_REGEX.finditer(unescaped_html):
        found = match.group(1).rstrip(".,;)]}")
        path_lower = urlparse(urljoin(final_url, found)).path.lower()
        if path_lower.endswith(STATIC_ASSET_EXTS):
            continue
        lower = found.lower()
        if any(tok in lower for tok in (".m3u8", ".mpd", ".mp4", ".webm", ".mov", "/hls/", "/manifest", "m3u8", "video", "stream", "playlist")):
            mtype = classify_media_url(found)
            if mtype == "embed" and any(tok in lower for tok in ("hls", "m3u8", "playlist", "manifest")):
                mtype = "hls"
            elif mtype == "embed":
                mtype = "video"
            add_candidate(found, "player_config", f"Player stream ({mtype.upper()})", mtype)

    return page_title, thumbnail, iframe_urls


def scan_page_media(url: str, custom_headers: dict[str, str] | None = None, *, scan_iframes: bool = True) -> dict[str, Any]:
    """Fetch a webpage (and up to 4 embedded player iframes) to extract non-DRM video/audio/HLS/DASH URLs."""
    validated_url = validate_public_url(url)
    headers = dict(DEFAULT_HEADERS)
    if custom_headers:
        for k, v in custom_headers.items():
            if k and v:
                headers[k] = v

    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    antibot_detected = False

    with httpx.Client(follow_redirects=True, timeout=15.0, headers=headers) as client:
        resp = client.get(validated_url)
        final_url = str(resp.url)
        validate_public_url(final_url)

        content_type = resp.headers.get("content-type", "").lower()

        if _is_antibot_page(resp.status_code, resp.text):
            return {
                "page_url": final_url,
                "page_title": PathNameHelper.from_url(final_url),
                "thumbnail": "",
                "candidates": [],
                "antibot_blocked": True,
            }

        resp.raise_for_status()

        # If the URL itself is already a direct media/manifest response
        if any(
            ct in content_type
            for ct in ("video/", "audio/", "application/vnd.apple.mpegurl", "application/x-mpegurl", "application/dash+xml")
        ):
            mtype = classify_media_url(final_url)
            if mtype == "embed":
                mtype = "hls" if "mpegurl" in content_type else ("dash" if "dash" in content_type else "video")
            return {
                "page_url": final_url,
                "page_title": PathNameHelper.from_url(final_url),
                "thumbnail": "",
                "candidates": [
                    {
                        "url": final_url,
                        "type": mtype,
                        "source": "direct_response",
                        "label": f"Direct {mtype.upper()} stream",
                        "referer": final_url,
                    }
                ],
                "antibot_blocked": False,
            }

        html = resp.text[:2_000_000]
        page_title, thumbnail, iframe_urls = _scan_html_document(html, final_url, seen, candidates)

        # Follow up to 4 non-ad iframes (1 level deep) if no direct HLS/DASH/video was found yet
        if scan_iframes and iframe_urls and not any(c["type"] in ("hls", "dash", "video") for c in candidates):
            for iframe_url in iframe_urls[:4]:
                try:
                    validate_public_url(iframe_url)
                    ir = client.get(iframe_url, headers={**headers, "Referer": final_url}, timeout=10.0)
                    if _is_antibot_page(ir.status_code, ir.text):
                        antibot_detected = True
                        continue
                    if ir.status_code >= 400:
                        continue
                    ir_final = str(ir.url)
                    validate_public_url(ir_final)
                    ir_ct = ir.headers.get("content-type", "").lower()
                    if any(
                        ct in ir_ct
                        for ct in ("video/", "audio/", "application/vnd.apple.mpegurl", "application/x-mpegurl", "application/dash+xml")
                    ):
                        mtype = "hls" if "mpegurl" in ir_ct else ("dash" if "dash" in ir_ct else "video")
                        if ir_final not in seen:
                            seen.add(ir_final)
                            candidates.append(
                                {
                                    "url": ir_final,
                                    "type": mtype,
                                    "source": "iframe:direct",
                                    "label": f"Iframe {mtype.upper()} stream",
                                    "referer": final_url,
                                }
                            )
                        continue
                    _scan_html_document(
                        ir.text[:1_500_000],
                        ir_final,
                        seen,
                        candidates,
                        source_prefix="iframe:",
                    )
                except Exception:
                    continue

    priority = {"hls": 0, "dash": 1, "video": 2, "embed": 3, "audio": 4}
    candidates.sort(key=lambda c: priority.get(c["type"], 9))

    return {
        "page_url": final_url,
        "page_title": page_title or PathNameHelper.from_url(final_url),
        "thumbnail": thumbnail,
        "candidates": candidates[:50],
        "antibot_blocked": antibot_detected and not candidates,
    }


def _extract_jsonld(obj: Any, add_candidate) -> None:
    if isinstance(obj, list):
        for item in obj:
            _extract_jsonld(item, add_candidate)
    elif isinstance(obj, dict):
        if "contentUrl" in obj and isinstance(obj["contentUrl"], str):
            add_candidate(obj["contentUrl"], "json-ld", obj.get("name") or "JSON-LD contentUrl")
        if "embedUrl" in obj and isinstance(obj["embedUrl"], str):
            add_candidate(obj["embedUrl"], "json-ld", obj.get("name") or "JSON-LD embedUrl", "embed")
        for val in obj.values():
            if isinstance(val, (dict, list)):
                _extract_jsonld(val, add_candidate)


class PathNameHelper:
    @staticmethod
    def from_url(url: str) -> str:
        parsed = urlparse(url)
        tail = parsed.path.rstrip("/").split("/")[-1]
        return tail or parsed.hostname or "media"
