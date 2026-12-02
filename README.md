# DownVid — Universal Local Video Downloader

**DownVid** is a minimalist, Cobalt-inspired web application for downloading videos, audio, playlists, and embedded streams **directly onto your computer** in maximum original quality.

## Features & Engine Coverage

DownVid automatically cascades through **5 extraction layers**:

1. **`yt-dlp` (with Node.js EJS runtime)** — 1,750+ supported websites (YouTube, Vimeo, Twitch, TikTok, Instagram, X/Twitter, Reddit, Bilibili, SoundCloud, Bandcamp, playlists, subtitles, SponsorBlock, clip trimming).
2. **`FFmpeg` Direct Stream Engine** — Lossless remuxing (`-c copy`) for direct HLS (`.m3u8`), DASH (`.mpd`), and `.mp4`/`.webm` links with custom `Referer` / `Origin` / `User-Agent` headers.
3. **`gallery-dl`** — 1,050+ additional gallery, image, and social media extractors.
4. **Static Deep Page & Iframe Scanner** — Scans `<video>`/`<audio>`/`<source>` tags, OpenGraph/JSON-LD, JS player configs, and 1 level of embedded iframes.
5. **Playwright Headless Chromium Fallback** — Passively renders JS-driven video pages and captures non-DRM `.m3u8` / `.mpd` / `.mp4` streams via network `Content-Type` headers and rendered DOM.
6. **Companion Browser Extension (`./extension`) + Bookmarklet** — Works in Chrome, Brave, Edge, and Firefox for 1-click page sending and live `Content-Type` stream sniffing.

> **Note:** DownVid intentionally does not bypass DRM-protected subscription services (Widevine, FairPlay, PlayReady) or CAPTCHA/anti-bot gates.

## Local Setup & Quick Start

### Prerequisites
- Python 3.11+
- Node.js 18+ & npm
- `ffmpeg`

### Install & Run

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

# Start locally
./start.sh
```

Open **http://127.0.0.1:8000** in your browser. Files save directly to `~/Downloads/DownVid` by default (configurable in **Settings**).

## Deployment

### 1. GitHub Pages (Static Frontend UI)
A GitHub Actions workflow ([`.github/workflows/pages.yml`](.github/workflows/pages.yml)) automatically builds and deploys the DownVid React UI to **https://conan0511.github.io/DownVid/**.
- In your GitHub repo, go to **Settings → Pages → Build and deployment → Source** and choose **GitHub Actions**.
- Because GitHub Pages is static-only (it cannot run Python/`yt-dlp`/`FFmpeg`), connect the UI to either:
  - Your local `./start.sh` server (`http://127.0.0.1:8000` — selected by default on `*.github.io`), **or**
  - A cloud backend URL in **Settings → Server Connection** (or set the repo Actions variable `VITE_API_BASE` to your cloud backend URL).

### 2. Cloud Full-Stack Deployment (Docker / Render / Railway)
Includes a production [`Dockerfile`](Dockerfile) and [`render.yaml`](render.yaml) blueprint with `DOWNVID_CLOUD_MODE=1` (automatically downloads completed files straight through the visitor's browser):
- **Render:** Create a new **Blueprint** or **Web Service (Docker)** pointing at `Conan0511/DownVid`.
- **Docker locally:**
  ```bash
  docker build -t downvid .
  docker run -p 8000:8000 downvid
  ```

## Companion Browser Extension

- **Chrome / Brave / Edge:** Open `chrome://extensions` → enable **Developer mode** → **Load unpacked** → select `./extension`.
- **Firefox:** Open `about:debugging#/runtime/this-firefox` → **Load Temporary Add-on** → select `./extension/manifest.json`.
