from __future__ import annotations

import ipaddress
import socket
from pathlib import Path
from urllib.parse import urlparse


class SecurityError(ValueError):
    """Raised when a URL or file path violates safety boundaries."""


def validate_public_url(url: str, *, allow_private: bool = False) -> str:
    """Validate that a URL is well-formed http(s) and does not point to private/internal hosts."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise SecurityError("URL cannot be empty.")

    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise SecurityError("Only http:// and https:// URLs are supported.")
    if not parsed.hostname:
        raise SecurityError("URL must contain a valid hostname.")

    hostname = parsed.hostname.lower()
    if not allow_private:
        if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".local"):
            raise SecurityError("Localhost and internal network URLs are not allowed.")

        # Check literal IP first
        try:
            ip = ipaddress.ip_address(hostname)
            if _is_private_ip(ip):
                raise SecurityError("Private or internal IP addresses are not allowed.")
        except ValueError:
            # Resolve DNS and check every returned IP
            try:
                infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
                for info in infos:
                    addr = info[4][0]
                    ip = ipaddress.ip_address(addr)
                    if _is_private_ip(ip):
                        raise SecurityError("URL resolves to a private or internal network address.")
            except socket.gaierror:
                # Let the downstream extractor handle DNS failures gracefully if needed
                pass

    return cleaned


def _is_private_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def safe_resolve_under(base_dir: Path, relative_path: str) -> Path:
    """Resolve a user-supplied relative path safely inside base_dir (prevents path traversal)."""
    base = base_dir.resolve()
    candidate = (base / relative_path).resolve()
    try:
        candidate.relative_to(base)
    except ValueError as exc:
        raise SecurityError("Invalid file path.") from exc
    return candidate


DRM_KEYWORDS = (
    "drm protected",
    "this video is drm",
    "widevine",
    "playready",
    "fairplay",
    "encrypted with drm",
    "known to use drm",
)


def is_drm_error(message: str) -> bool:
    lower = (message or "").lower()
    return any(k in lower for k in DRM_KEYWORDS)


def format_user_error(message: str) -> str:
    if is_drm_error(message):
        return (
            "This video is protected by DRM (e.g., Widevine/FairPlay). "
            "DownVid only downloads publicly accessible or user-authorized non-DRM media."
        )
    return message
