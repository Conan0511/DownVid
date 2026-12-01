# DownVid — Universal Local Video Downloader

**DownVid** is a minimalist, Cobalt-inspired local web application for downloading videos, audio, playlists, and embedded streams **directly onto your computer** in maximum original quality.

## Features & Engine Coverage

DownVid automatically cascades through **5 extraction layers**:

1. **`yt-dlp` (with Node.js EJS runtime)** — 1,750+ supported websites (YouTube, Vimeo, Twitch, TikTok, Instagram, X/Twitter, Reddit, Bilibili, SoundCloud, Bandcamp, playlists, subtitles, SponsorBlock, clip trimming).
2. **`FFmpeg` Direct Stream Engine** — Lossless remuxing (`-c copy`) for direct HLS (`.m3u8`), DASH (`.mpd`), and `.mp4`/`.webm` links with custom `Referer` / `Origin` / `User-Agent` headers.
3. **`gallery-dl`** — 1,050+ additional gallery, image, and social media extractors.
4. **Static Deep Page & Iframe Scanner** — Scans `<video>`/`<audio>`/`<source>` tags, OpenGraph/JSON-LD, JS player configs, and 1 level of embedded iframes.
5. **Playwright Headless Chromium Fallback** — Passively renders JS-driven video pages and captures non-DRM `.m3u8` / `.mpd` / `.mp4` streams via network `Content-Type` headers and rendered DOM.
6. **Companion Browser Extension (`./extension`) + Bookmarklet** — Works in Chrome, Brave, Edge, and Firefox for 1-click page sending and live `Content-Type` stream sniffing.

> **Note:** DownVid intentionally does not bypass DRM-protected subscription services (Widevine, FairPlay, PlayReady) or CAPTCHA/anti-bot gates.

## Setup & Quick Start

### Prerequisites
- Python 3.11+
- Node.js 18+ & npm
- `ffmpeg`

### Install

```bash
git clone https://github.com/Conan0511/DownVid.git
cd DownVid

# Python backend environment
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
.venv/bin/playwright install chromium

# React frontend build
npm --prefix frontend install
npm --prefix frontend run build
```

### Run

```bash
./start.sh
```

Open **http://127.0.0.1:8000** in your browser. Files save directly to `~/Downloads/DownVid` by default (configurable in **Settings**).

### Custom Port or Download Folder

```bash
PORT=8080 DOWNVID_DOWNLOAD_DIR="$HOME/Downloads/DownVid" ./start.sh
```

## Installing the Companion Browser Extension

- **Chrome / Brave / Edge:** Open `chrome://extensions` → enable **Developer mode** → **Load unpacked** → select `./extension`.
- **Firefox:** Open `about:debugging#/runtime/this-firefox` → **Load Temporary Add-on** → select `./extension/manifest.json`.
