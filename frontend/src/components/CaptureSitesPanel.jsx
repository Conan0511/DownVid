import React, { useEffect, useState } from 'react'
import { Search, Copy, Puzzle, Bookmark } from 'lucide-react'
import { api, getApiBase } from '../api'

export default function CaptureSitesPanel({ onNotify }) {
  const [query, setQuery] = useState('')
  const [sitesData, setSitesData] = useState({ total_ytdlp: 0, total_gallery_dl: 0, matched: 0, sites: [] })
  const [loading, setLoading] = useState(false)

  const origin = getApiBase() || (typeof window !== 'undefined' ? window.location.origin : 'http://127.0.0.1:8000')
  const bookmarkletHref = `javascript:(function(){fetch('${origin}/api/downloads',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:location.href,referer:location.href,title:document.title})}).then(function(r){if(!r.ok)throw new Error(r.status);alert('Queued in DownVid!');}).catch(function(e){alert('DownVid error: '+e.message);});})();`

  useEffect(() => {
    let active = true
    const timer = setTimeout(async () => {
      setLoading(true)
      try {
        const res = await api.listSites(query, 240)
        if (active) setSitesData(res)
      } catch {
        // ignore
      } finally {
        if (active) setLoading(false)
      }
    }, 180)
    return () => {
      active = false
      clearTimeout(timer)
    }
  }, [query])

  const copyCode = async () => {
    try {
      await navigator.clipboard.writeText(bookmarkletHref)
      onNotify('copied bookmarklet')
    } catch {
      onNotify('copy failed', 'error')
    }
  }

  return (
    <div className="w-full max-w-3xl mx-auto px-4 sm:px-8 py-10 space-y-8 animate-in">
      <div>
        <h2 className="text-xl font-semibold tracking-[-0.02em] text-white">capture &amp; sites</h2>
        <p className="text-xs text-zinc-500 mt-1">
          {(sitesData.total_ytdlp + sitesData.total_gallery_dl).toLocaleString()} extractors + direct hls/dash streams + browser sniffer
        </p>
      </div>

      {/* Two Minimal Capture Cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="rounded-2xl surface p-5 space-y-3">
          <div className="flex items-center gap-2 text-sm font-medium text-white">
            <Puzzle className="w-4 h-4 text-zinc-400" />
            companion extension
          </div>
          <p className="text-xs text-zinc-400 leading-relaxed">
            for sites that load video via javascript or aren&apos;t in yt-dlp: detects <span className="font-mono text-zinc-200">.m3u8</span> / <span className="font-mono text-zinc-200">.mpd</span> / <span className="font-mono text-zinc-200">.mp4</span> and extensionless streams via response headers, forwarding referer &amp; origin automatically.
          </p>
          <div className="pt-2 border-t border-zinc-900 text-[11px] text-zinc-500 space-y-1.5 font-mono">
            <div><span className="text-zinc-300">chrome / brave / edge:</span> chrome://extensions → developer mode → load unpacked → ./extension</div>
            <div><span className="text-zinc-300">firefox:</span> about:debugging#/runtime/this-firefox → load temporary add-on → ./extension/manifest.json</div>
          </div>
        </div>

        <div className="rounded-2xl surface p-5 flex flex-col justify-between gap-4">
          <div className="space-y-3">
            <div className="flex items-center gap-2 text-sm font-medium text-white">
              <Bookmark className="w-4 h-4 text-zinc-400" />
              bookmarklet
            </div>
            <p className="text-xs text-zinc-400 leading-relaxed">
              drag this to your bookmarks bar to save from any browser without installing an extension.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <a
              href={bookmarkletHref}
              onClick={(e) => {
                e.preventDefault()
                onNotify('drag this onto your bookmarks bar')
              }}
              draggable
              className="px-3.5 py-2 rounded-xl bg-white hover:bg-zinc-200 text-black text-xs font-semibold cursor-grab active:cursor-grabbing transition"
            >
              save to DownVid
            </a>
            <button
              type="button"
              onClick={copyCode}
              className="px-3 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-zinc-300 text-xs flex items-center gap-1.5 transition cursor-pointer"
            >
              <Copy className="w-3.5 h-3.5" /> copy
            </button>
          </div>
        </div>
      </div>

      {/* Supported Sites Directory */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="text-xs text-zinc-400 tabular-nums">
            {loading
              ? 'searching...'
              : `${sitesData.matched.toLocaleString()} matching yt-dlp extractors (+ ${sitesData.total_gallery_dl.toLocaleString()} gallery-dl)`}
          </div>
          <div className="relative w-full sm:w-64">
            <Search className="w-3.5 h-3.5 text-zinc-600 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="search sites..."
              className="w-full rounded-xl bg-[#0d0d0f] border border-zinc-900 focus:border-zinc-600 pl-8 pr-3 py-1.5 text-xs text-white placeholder-zinc-600 focus:outline-none transition"
            />
          </div>
        </div>

        <div className="rounded-2xl surface p-3">
          <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-4 gap-1.5 max-h-[380px] overflow-y-auto pr-1">
            {sitesData.sites.map((s) => (
              <div
                key={s.name}
                title={s.description || s.name}
                className="px-2.5 py-1.5 rounded-lg bg-black/70 border border-zinc-900/90 text-[11px] text-zinc-400 hover:text-white hover:border-zinc-700 truncate transition"
              >
                {s.name}
              </div>
            ))}
          </div>
        </div>

        <p className="text-[11px] text-zinc-600">
          note: drm-encrypted subscription services (widevine / fairplay) are not supported.
        </p>
      </div>
    </div>
  )
}
