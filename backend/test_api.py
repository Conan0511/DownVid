from __future__ import annotations

from pathlib import Path
from fastapi.testclient import TestClient

from backend.main import app
from backend.scanner import _scan_html_document


def test_scanner_patterns() -> None:
    html = """
    <html><head><title>Sample Video Page</title></head>
    <body>
      <script>
        var player = jwplayer('v').setup({
          file: '//cdn.example.com/media/master.m3u8?token=abc',
          src: '/streams/clip.mp4'
        });
        hls.loadSource('https://video.example.com/hls/live/playlist.m3u8');
      </script>
      <iframe data-lazy-src="https://player.vimeo.com/video/123456"></iframe>
    </body></html>
    """
    seen: set[str] = set()
    cands: list[dict] = []
    title, _, _ = _scan_html_document(html, "https://example.com/watch?id=1", seen, cands)
    urls = {c["url"] for c in cands}
    assert title == "Sample Video Page"
    assert "https://cdn.example.com/media/master.m3u8?token=abc" in urls, urls
    assert "https://example.com/streams/clip.mp4" in urls, urls
    assert "https://video.example.com/hls/live/playlist.m3u8" in urls, urls
    assert "https://player.vimeo.com/video/123456" in urls, urls
    print(f"OK: scanner generic JS player & lazy-iframe detection ({len(cands)} streams)")


def run_tests() -> None:
    test_scanner_patterns()
    with TestClient(app) as client:
        # 1. Health check
        r = client.get("/api/health")
        assert r.status_code == 200, r.text
        health = r.json()
        assert health["status"] == "ok"
        assert health["versions"]["yt_dlp"]
        assert "ffmpeg" in health["versions"]["ffmpeg"].lower()
        print("OK: /api/health", health["versions"])

        # 2. Supported sites search
        r = client.get("/api/sites?q=youtube&limit=10")
        assert r.status_code == 200
        sites = r.json()
        assert sites["total_ytdlp"] > 1000
        assert sites["total_gallery_dl"] > 100
        assert len(sites["sites"]) > 0
        print(f"OK: /api/sites ({sites['total_ytdlp']} yt-dlp + {sites['total_gallery_dl']} gallery-dl)")

        # 3. SSRF protection blocks localhost / private IPs
        for bad_url in ("http://127.0.0.1:8000/api/health", "http://localhost/test", "file:///etc/passwd", "http://169.254.169.254/latest"):
            r = client.post("/api/inspect", json={"url": bad_url})
            assert r.status_code == 400, f"Expected 400 for {bad_url}, got {r.status_code}"
        print("OK: SSRF and scheme validation")

        # 4. Settings read & update
        r = client.get("/api/settings")
        assert r.status_code == 200
        orig_dir = r.json()["settings"]["download_dir"]
        r = client.put("/api/settings", json={"max_concurrent": 4, "embed_metadata": True})
        assert r.status_code == 200
        assert r.json()["settings"]["max_concurrent"] == 4
        print("OK: /api/settings (download_dir =", orig_dir, ")")

        # 5. Library endpoint & path traversal protection
        r = client.get("/api/library")
        assert r.status_code == 200
        assert "files" in r.json()
        r = client.get("/api/files/%2e%2e/%2e%2e/etc/passwd")
        assert r.status_code in (400, 404), f"Got {r.status_code}: {r.text[:200]}"
        print("OK: /api/library & path traversal protection")

        # 6. SPA frontend served at /
        r = client.get("/")
        assert r.status_code == 200
        assert "downvid" in r.text.lower()
        print("OK: Built React SPA served at /")


if __name__ == "__main__":
    run_tests()
    print("ALL TESTS PASSED!")
