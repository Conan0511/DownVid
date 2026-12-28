from __future__ import annotations

import re
import shutil
import time
from typing import Any
from urllib.parse import urljoin, urlparse

from .scanner import ANTIBOT_MARKERS, PathNameHelper, classify_media_url
from .security import SecurityError, validate_public_url

MEDIA_URL_PATTERN = re.compile(
    r"\.(?:m3u8|mpd|mp4|webm|mov|m4v|mp3|m4a|opus|flac)(?:\?|$)",
    re.IGNORECASE,
)
CHUNK_NOISE_PATTERN = re.compile(
    r"(?:\.(?:ts|m4s|m4f|vtt|key)(?:\?|$)|seg-\d+|chunk[_-]?\d+|fragment[_-]?\d+|init\.mp4)",
    re.IGNORECASE,
)
DRM_MANIFEST_MARKERS = (
    "method=sample-aes",
    "com.widevine.alpha",
    "com.microsoft.playready",
    "com.apple.streamingkeydelivery",
    "urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed",
    "urn:mpeg:dash:mp4protection",
)


def is_playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:
        return False


def _classify_content_type(ct: str) -> str | None:
    lower = (ct or "").lower()
    if "mpegurl" in lower or "vnd.apple.mpegurl" in lower:
        return "hls"
    if "dash+xml" in lower:
        return "dash"
    if lower.startswith("video/"):
        return "video"
    if lower.startswith("audio/"):
        return "audio"
    return None


def _find_system_chromium() -> str | None:
    for binary in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable", "brave-browser"):
        path = shutil.which(binary)
        if path:
            return path
    return None


def _launch_chromium(pw):
    try:
        return pw.chromium.launch(headless=True)
    except Exception as first_err:
        sys_bin = _find_system_chromium()
        if sys_bin:
            try:
                return pw.chromium.launch(headless=True, executable_path=sys_bin)
            except Exception:
                pass
        msg = str(first_err)
        if "Executable doesn't exist" in msg:
            raise RuntimeError(
                "Headless Chromium is not installed. Run `.venv/bin/playwright install chromium` and retry."
            ) from first_err
        raise RuntimeError(f"Headless browser failed to start: {msg.splitlines()[0]}") from first_err


def sniff_js_page_media(
    url: str,
    custom_headers: dict[str, str] | None = None,
    *,
    timeout_sec: float = 18.0,
) -> dict[str, Any]:
    """
    Render a JS webpage in headless Chromium and passively observe non-DRM
    HLS / DASH / HTML5 media streams. Stops cleanly on anti-bot gates or DRM.
    """
    clean_url = validate_public_url(url)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is not installed.") from exc

    seen: set[str] = set()
    candidates: list[dict[str, Any]] = []
    drm_detected = False
    antibot_blocked = False
    page_title = ""
    thumbnail = ""
    final_url = clean_url

    def add_candidate(
        raw_url: str,
        mtype: str,
        source: str,
        *,
        referer: str = "",
        origin: str = "",
        user_agent: str = "",
    ) -> None:
        if not raw_url or raw_url.startswith(("blob:", "data:", "javascript:")):
            return
        if CHUNK_NOISE_PATTERN.search(raw_url) and mtype not in ("hls", "dash"):
            return
        try:
            validate_public_url(raw_url)
        except SecurityError:
            return
        if raw_url in seen:
            return
        seen.add(raw_url)
        candidates.append(
            {
                "url": raw_url,
                "type": mtype,
                "source": source,
                "label": f"{mtype.upper()} ({source})",
                "referer": referer or final_url,
                "origin": origin,
                "user_agent": user_agent,
            }
        )

    with sync_playwright() as pw:
        browser = _launch_chromium(pw)
        try:
            extra_headers = {}
            user_agent = (
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
            )
            if custom_headers:
                if custom_headers.get("User-Agent"):
                    user_agent = custom_headers["User-Agent"]
                for k, v in custom_headers.items():
                    if k.lower() != "user-agent" and v:
                        extra_headers[k] = v

            context = browser.new_context(
                user_agent=user_agent,
                extra_http_headers=extra_headers or None,
                viewport={"width": 1280, "height": 800},
            )
            page = context.new_page()

            # SSRF guard on every network request triggered by the page
            def _ssrf_route(route):
                req_url = route.request.url
                if req_url.startswith(("http://", "https://")):
                    try:
                        validate_public_url(req_url)
                    except SecurityError:
                        route.abort("blockedbyclient")
                        return
                route.continue_()

            page.route("**/*", _ssrf_route)

            def _on_response(response) -> None:
                nonlocal drm_detected
                try:
                    status = response.status
                    if status < 200 or status >= 400:
                        return
                    resp_url = response.url
                    if not resp_url.startswith(("http://", "https://")):
                        return
                    headers = response.headers or {}
                    ct = headers.get("content-type", "")
                    cl_raw = headers.get("content-length", "0")
                    try:
                        content_len = int(cl_raw)
                    except ValueError:
                        content_len = 0

                    mtype = _classify_content_type(ct)
                    if not mtype and MEDIA_URL_PATTERN.search(resp_url):
                        mtype = classify_media_url(resp_url)

                    # RFC 8216 check: some CDNs serve HLS manifests as text/plain or octet-stream without .m3u8 extension
                    body_preview = ""
                    if not mtype and any(tok in resp_url.lower() for tok in ("m3u8", "hls", "playlist", "master", "manifest")):
                        ct_low = ct.lower()
                        if (not ct_low or any(t in ct_low for t in ("text/", "octet-stream", "application/json", "mpegurl"))) and content_len < 256_000:
                            try:
                                body_preview = response.text()[:200_000]
                                if body_preview.lstrip().startswith("#EXTM3U"):
                                    mtype = "hls"
                            except Exception:
                                pass

                    if not mtype:
                        return

                    # Ignore tiny video/audio thumbnails or notification sounds
                    if mtype in ("video", "audio") and 0 < content_len < 150_000:
                        return

                    # Inspect small HLS/DASH manifests for DRM markers (never bypass DRM)
                    if mtype in ("hls", "dash") and content_len < 512_000:
                        try:
                            body = (body_preview or response.text()[:200_000]).lower()
                            if any(marker in body for marker in DRM_MANIFEST_MARKERS):
                                drm_detected = True
                                return
                        except Exception:
                            pass

                    req_headers = response.request.headers or {}
                    add_candidate(
                        resp_url,
                        mtype,
                        "browser_network",
                        referer=req_headers.get("referer") or final_url,
                        origin=req_headers.get("origin") or "",
                        user_agent=req_headers.get("user-agent") or user_agent,
                    )
                except Exception:
                    return

            page.on("response", _on_response)

            resp = page.goto(clean_url, wait_until="domcontentloaded", timeout=int(timeout_sec * 1000))
            final_url = page.url or clean_url
            validate_public_url(final_url)

            # Check for CAPTCHA / anti-bot gate immediately — never attempt to bypass it
            try:
                snippet = page.content()[:30_000].lower()
                resp_status = resp.status if resp else 200
                if (resp_status in (403, 429, 503) and any(m in snippet for m in ANTIBOT_MARKERS)) or (
                    "<title>just a moment...</title>" in snippet
                ):
                    antibot_blocked = True
            except Exception:
                pass

            if not antibot_blocked:
                # Give JS players a short window to initialize and request manifests
                deadline = time.monotonic() + min(8.0, timeout_sec / 2.0)
                while time.monotonic() < deadline:
                    page.wait_for_timeout(500)
                    if drm_detected:
                        break
                    # Stop early once we have an HLS/DASH master stream and players have settled
                    if any(c["type"] in ("hls", "dash") for c in candidates) and (deadline - time.monotonic()) < 5.5:
                        break

                # Inspect rendered DOM across main page and embedded child iframes for <video>/<audio>/<source>
                try:
                    page_title = (page.title() or "").strip()
                    meta_info = page.evaluate(
                        """() => ({
                            ogTitle: document.querySelector('meta[property="og:title"]')?.content || '',
                            ogImage: document.querySelector('meta[property="og:image"]')?.content || '',
                        })"""
                    )
                    if meta_info.get("ogTitle"):
                        page_title = meta_info["ogTitle"].strip()
                    if meta_info.get("ogImage"):
                        thumbnail = urljoin(final_url, meta_info["ogImage"].strip())

                    for frame in page.frames[:8]:
                        try:
                            frame_url = frame.url or final_url
                            if not frame_url.startswith(("http://", "https://")):
                                continue
                            media_items = frame.evaluate(
                                """() => {
                                    const media = [];
                                    document.querySelectorAll('video, audio').forEach((el) => {
                                        const tag = el.tagName.toLowerCase();
                                        if (el.currentSrc && !el.currentSrc.startsWith('blob:')) {
                                            media.push({ url: el.currentSrc, tag });
                                        }
                                        if (el.src && !el.src.startsWith('blob:')) {
                                            media.push({ url: el.src, tag });
                                        }
                                        el.querySelectorAll('source').forEach((s) => {
                                            if (s.src && !s.src.startsWith('blob:')) {
                                                media.push({ url: s.src, tag, type: s.type || '' });
                                            }
                                        });
                                    });
                                    return media;
                                }"""
                            )
                            src_label = "browser_dom" if frame == page.main_frame else "browser_iframe_dom"
                            for item in media_items or []:
                                raw = item.get("url") or ""
                                if not raw:
                                    continue
                                abs_u = urljoin(frame_url, raw)
                                mtype = _classify_content_type(item.get("type", "")) or classify_media_url(abs_u)
                                if mtype == "embed":
                                    mtype = "audio" if item.get("tag") == "audio" else "video"
                                add_candidate(abs_u, mtype, src_label, referer=frame_url, user_agent=user_agent)
                        except Exception:
                            continue
                except Exception:
                    pass

            context.close()
        finally:
            browser.close()

    priority = {"hls": 0, "dash": 1, "video": 2, "audio": 3, "embed": 4}
    candidates.sort(key=lambda c: priority.get(c["type"], 9))

    return {
        "page_url": final_url,
        "page_title": page_title or PathNameHelper.from_url(final_url),
        "thumbnail": thumbnail,
        "candidates": candidates[:40],
        "antibot_blocked": antibot_blocked,
        "drm_detected": drm_detected,
    }
