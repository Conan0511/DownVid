from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = BASE_DIR / "backend"
FRONTEND_DIST_DIR = BASE_DIR / "frontend" / "dist"
DB_PATH = BACKEND_DIR / "downvid.db"
COOKIES_DIR = BACKEND_DIR / "cookies"
COOKIES_FILE = COOKIES_DIR / "cookies.txt"


def _default_download_dir() -> str:
    env_dir = os.environ.get("DOWNVID_DOWNLOAD_DIR")
    if env_dir:
        return str(Path(env_dir).expanduser().resolve())
    # Prefer ~/Downloads/DownVid if ~/Downloads is writable, otherwise local ./downloads
    user_downloads = Path.home() / "Downloads"
    preferred = user_downloads / "DownVid"
    try:
        if user_downloads.exists() and os.access(user_downloads, os.W_OK):
            preferred.mkdir(parents=True, exist_ok=True)
            return str(preferred.resolve())
    except OSError:
        pass
    local_dir = BASE_DIR / "downloads"
    local_dir.mkdir(parents=True, exist_ok=True)
    return str(local_dir.resolve())


DEFAULT_SETTINGS: dict = {
    "download_dir": _default_download_dir(),
    "max_concurrent": 3,
    "default_preset": "best_mkv",
    "embed_metadata": True,
    "embed_thumbnail": True,
    "embed_subtitles": False,
    "subtitle_langs": "en",
    "sponsorblock": False,
    "cookies_browser": "",
    "filename_template": "%(title).180B [%(id)s].%(ext)s",
    "subfolder_by_site": False,
}

COOKIES_DIR.mkdir(parents=True, exist_ok=True)
