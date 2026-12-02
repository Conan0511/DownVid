import React, { useEffect, useState, useRef } from 'react'
import {
  ArrowRight,
  Link2,
  X,
  Loader2,
  SlidersHorizontal,
  FolderOpen,
  Download,
  RotateCcw,
  Trash2,
  Upload,
  Check,
  Film,
  Music,
  ChevronDown,
} from 'lucide-react'
import { api, formatBytes, formatDuration, formatEta, formatSpeed } from '../api'

const VIDEO_QUALITIES = [
  { id: 'best_mkv', label: 'best (max)' },
  { id: 'best_mp4', label: 'best mp4' },
  { id: '2160p', label: '4k' },
  { id: '1080p', label: '1080p' },
  { id: '720p', label: '720p' },
  { id: '480p', label: '480p' },
]

const AUDIO_QUALITIES = [
  { id: 'audio_flac', label: 'flac lossless' },
  { id: 'audio_mp3', label: 'mp3 320k' },
  { id: 'audio_m4a', label: 'm4a' },
  { id: 'audio_opus', label: 'opus' },
]

const ENGINES = [
  { id: 'auto', label: 'auto (all engines)' },
  { id: 'yt_dlp', label: 'yt-dlp' },
  { id: 'browser', label: 'headless browser (js)' },
  { id: 'ffmpeg', label: 'ffmpeg stream' },
  { id: 'scan', label: 'deep page scan' },
  { id: 'gallery_dl', label: 'gallery-dl' },
]

export default function DownloadPanel({
  jobs,
  settings,
  downloadDir,
  connected,
  serverUrl,
  onNotify,
  onRefreshLibrary,
  onOpenSites,
  onOpenSettings,
}) {
  // Primary mode: 'auto' (video) | 'audio' | 'pick' (inspect before saving)
  const [mode, setMode] = useState('auto')
  const [videoPreset, setVideoPreset] = useState(() => {
    if (typeof navigator !== 'undefined' && /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent)) {
      return 'best_mp4'
    }
    return 'best_mkv'
  })
  const [audioPreset, setAudioPreset] = useState('audio_flac')

  const [url, setUrl] = useState('')
  const [batchMode, setBatchMode] = useState(false)
  const [batchText, setBatchText] = useState('')
  const [showMore, setShowMore] = useState(false)
  const [showQualityMenu, setShowQualityMenu] = useState(false)

  // Support Android PWA Share Target (?url=... or ?text=...) and iOS Shortcuts
  useEffect(() => {
    if (typeof window === 'undefined') return
    const params = new URLSearchParams(window.location.search)
    const raw = params.get('url') || params.get('text') || ''
    if (raw) {
      const match = raw.match(/https?:\/\/\S+/i)
      const extracted = match ? match[0] : raw.trim()
      if (extracted) {
        setUrl(extracted)
        window.history.replaceState({}, '', window.location.pathname)
      }
    }
  }, [])

  useEffect(() => {
    if (!showQualityMenu) return
    const onKey = (e) => {
      if (e.key === 'Escape') setShowQualityMenu(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [showQualityMenu])

  // Power-user options (hidden cleanly inside "more")
  const [engine, setEngine] = useState('auto')
  const [allowPlaylist, setAllowPlaylist] = useState(false)
  const [playlistItems, setPlaylistItems] = useState('')
  const [clipStart, setClipStart] = useState('')
  const [clipEnd, setClipEnd] = useState('')
  const [embedSubtitles, setEmbedSubtitles] = useState(Boolean(settings?.embed_subtitles))
  const [subtitleLangs, setSubtitleLangs] = useState(settings?.subtitle_langs || 'en')
  const [embedThumbnail, setEmbedThumbnail] = useState(settings?.embed_thumbnail ?? true)
  const [embedMetadata, setEmbedMetadata] = useState(settings?.embed_metadata ?? true)
  const [sponsorblock, setSponsorblock] = useState(Boolean(settings?.sponsorblock))
  const [referer, setReferer] = useState('')
  const [userAgent, setUserAgent] = useState('')

  // Inspect state
  const [busy, setBusy] = useState(false)
  const [inspectResult, setInspectResult] = useState(null)
  const [inspectError, setInspectError] = useState('')
  const [selectedFormatId, setSelectedFormatId] = useState('')
  const fileInputRef = useRef(null)

  const activePreset = mode === 'audio' ? audioPreset : videoPreset

  const handlePaste = async () => {
    try {
      const text = await navigator.clipboard.readText()
      if (!text) return
      if (batchMode) {
        setBatchText((prev) => (prev ? `${prev}\n${text.trim()}` : text.trim()))
      } else {
        setUrl(text.trim())
      }
    } catch {
      onNotify('press ctrl+v to paste', 'error')
    }
  }

  const handleUploadTxt = (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    const reader = new FileReader()
    reader.onload = () => {
      const content = String(reader.result || '')
      setBatchText((prev) => (prev ? `${prev}\n${content}` : content))
      setBatchMode(true)
    }
    reader.readAsText(file)
    e.target.value = ''
  }

  const runInspect = async (overrideEngine = null) => {
    const targetUrl = url.trim()
    if (!targetUrl) return
    setBusy(true)
    setInspectError('')
    setInspectResult(null)
    setSelectedFormatId('')
    try {
      const res = await api.inspect({
        url: targetUrl,
        engine: overrideEngine || engine,
        allow_playlist: true,
        referer,
        user_agent: userAgent,
      })
      setInspectResult(res)
      if (res.is_playlist) setAllowPlaylist(true)
    } catch (err) {
      setInspectError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const enqueueSingle = async (override = {}) => {
    const targetUrl = (override.url || url).trim()
    if (!targetUrl) return
    setBusy(true)
    setInspectError('')
    try {
      await api.enqueueDownload({
        url: targetUrl,
        engine: override.engine || (engine === 'scan' ? 'auto' : engine),
        preset: override.preset || activePreset,
        format_id: override.format_id ?? selectedFormatId,
        title: override.title || inspectResult?.title || '',
        thumbnail: override.thumbnail || inspectResult?.thumbnail || '',
        extractor: override.extractor || inspectResult?.extractor || '',
        duration: inspectResult?.duration ?? null,
        allow_playlist: override.allow_playlist ?? allowPlaylist,
        playlist_items: playlistItems,
        clip_start: clipStart,
        clip_end: clipEnd,
        embed_subtitles: embedSubtitles,
        subtitle_langs: subtitleLangs,
        embed_thumbnail: embedThumbnail,
        embed_metadata: embedMetadata,
        sponsorblock,
        referer: override.referer ?? referer,
        user_agent: userAgent,
      })
      onNotify('saving to your computer')
      if (!override.keepInspect) {
        setUrl('')
        setInspectResult(null)
        setSelectedFormatId('')
      }
    } catch (err) {
      setInspectError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const enqueueBatch = async () => {
    const urls = batchText
      .split(/\r?\n/)
      .map((u) => u.trim())
      .filter((u) => u && !u.startsWith('#'))
    if (!urls.length) return
    setBusy(true)
    setInspectError('')
    try {
      const res = await api.enqueueBatch({
        urls,
        engine: engine === 'scan' ? 'auto' : engine,
        preset: activePreset,
        allow_playlist: allowPlaylist,
        embed_subtitles: embedSubtitles,
        subtitle_langs: subtitleLangs,
        embed_thumbnail: embedThumbnail,
        embed_metadata: embedMetadata,
        sponsorblock,
        referer,
        user_agent: userAgent,
      })
      const count = res.jobs?.length || 0
      onNotify(`queued ${count} link${count === 1 ? '' : 's'}`)
      if (count > 0) {
        setBatchText('')
        setBatchMode(false)
      }
    } catch (err) {
      setInspectError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSubmit = (e) => {
    e?.preventDefault()
    if (batchMode) {
      enqueueBatch()
      return
    }
    if (!url.trim()) return
    if (mode === 'pick' || engine === 'scan' || engine === 'browser') {
      runInspect()
    } else {
      enqueueSingle()
    }
  }

  const relativePathFromJob = (job) => {
    if (!job.filepath || !downloadDir) return ''
    const normRoot = downloadDir.replace(/\/+$/, '')
    if (job.filepath.startsWith(normRoot + '/')) {
      return job.filepath.slice(normRoot.length + 1)
    }
    return job.filename || ''
  }

  const shortDir = downloadDir ? downloadDir.replace(/^\/home\/[^/]+/, '~') : '~/Downloads/DownVid'
  const hasContentBelow = jobs.length > 0 || Boolean(inspectResult) || Boolean(inspectError) || showMore || batchMode

  return (
    <div className="flex-1 flex flex-col justify-between px-4 sm:px-8 py-8 min-h-[calc(100vh-4rem)] md:min-h-screen">
      {/* Main Centered Stage */}
      <div
        className={`w-full max-w-[640px] mx-auto flex-1 flex flex-col transition-all duration-300 ${
          hasContentBelow ? 'justify-start pt-6 sm:pt-12' : 'justify-center pb-14'
        }`}
      >
        {/* Minimalist Iconic Mark */}
        <div className="flex flex-col items-center text-center mb-7 select-none">
          <div className="mb-3 text-white">
            <svg viewBox="0 0 36 36" className="w-9 h-9" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round">
              <path d="M10 11l8 8 8-8" />
              <path d="M10 19l8 8 8-8" opacity="0.45" />
            </svg>
          </div>
          <h1 className="text-[22px] font-semibold tracking-[-0.03em] text-white">DownVid</h1>
        </div>

        {/* Iconic Link Input */}
        <form onSubmit={handleSubmit} className="w-full">
          {!batchMode ? (
            <div className="relative flex items-center h-14 rounded-2xl bg-black/55 backdrop-blur-xl border border-white/[0.12] focus-within:border-white/40 transition-colors px-3.5 gap-2.5 shadow-[0_8px_40px_rgba(0,0,0,0.45),0_0_50px_rgba(255,255,255,0.04)]">
              <Link2 className="w-[18px] h-[18px] text-zinc-500 shrink-0" />
              <input
                type="url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="paste the link here"
                autoFocus
                className="flex-1 bg-transparent text-[15px] text-white placeholder-zinc-600 focus:outline-none min-w-0"
              />
              {!url ? (
                <button
                  type="button"
                  onClick={handlePaste}
                  className="px-3 py-1.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-zinc-400 hover:text-white text-xs font-medium transition cursor-pointer shrink-0"
                >
                  paste
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => {
                    setUrl('')
                    setInspectResult(null)
                    setInspectError('')
                  }}
                  className="p-1.5 rounded-lg text-zinc-500 hover:text-white transition cursor-pointer shrink-0"
                  title="clear"
                >
                  <X className="w-4 h-4" />
                </button>
              )}
              <button
                type="submit"
                disabled={busy || !url.trim()}
                title={mode === 'pick' ? 'Inspect formats' : 'Download'}
                className="h-9 px-3.5 rounded-xl bg-white hover:bg-zinc-200 disabled:bg-zinc-900 disabled:text-zinc-600 text-black font-medium text-xs flex items-center justify-center gap-1 active:scale-95 transition cursor-pointer shrink-0"
              >
                {busy ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <ArrowRight className="w-4 h-4" strokeWidth={2.4} />
                )}
              </button>
            </div>
          ) : (
            <div className="rounded-2xl bg-[#0d0d0f] border border-zinc-800 focus-within:border-zinc-500 p-3.5 space-y-3 animate-in">
              <textarea
                rows={4}
                value={batchText}
                onChange={(e) => setBatchText(e.target.value)}
                placeholder={"paste multiple links, one per line...\nhttps://youtube.com/watch?v=...\nhttps://vimeo.com/..."}
                className="w-full bg-transparent text-sm text-white placeholder-zinc-600 font-mono focus:outline-none resize-none"
              />
              <div className="flex items-center justify-between pt-2 border-t border-zinc-900">
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => fileInputRef.current?.click()}
                    className="px-2.5 py-1.5 rounded-lg bg-zinc-900 hover:bg-zinc-800 text-zinc-400 hover:text-white text-xs flex items-center gap-1.5 transition cursor-pointer"
                  >
                    <Upload className="w-3.5 h-3.5" /> import .txt
                  </button>
                  <input ref={fileInputRef} type="file" accept=".txt,text/plain" onChange={handleUploadTxt} className="hidden" />
                  <button
                    type="button"
                    onClick={() => setBatchMode(false)}
                    className="px-2.5 py-1.5 rounded-lg text-zinc-500 hover:text-white text-xs transition cursor-pointer"
                  >
                    single link
                  </button>
                </div>
                <button
                  type="submit"
                  disabled={busy || !batchText.trim()}
                  className="px-4 py-1.5 rounded-xl bg-white hover:bg-zinc-200 disabled:bg-zinc-900 disabled:text-zinc-600 text-black text-xs font-semibold flex items-center gap-1.5 transition cursor-pointer"
                >
                  {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <ArrowRight className="w-3.5 h-3.5" />}
                  queue all
                </button>
              </div>
            </div>
          )}
        </form>

        {/* Cobalt-Style Minimal Control Strip */}
        <div className="mt-3.5 flex flex-wrap items-center justify-between gap-2">
          {/* 3-Way Mode Pill */}
          <div className="inline-flex items-center rounded-xl bg-black/55 backdrop-blur-xl border border-white/[0.09] p-1">
            {[
              { id: 'auto', label: 'auto' },
              { id: 'audio', label: 'audio' },
              { id: 'pick', label: 'pick' },
            ].map((m) => (
              <button
                key={m.id}
                type="button"
                onClick={() => setMode(m.id)}
                className={`px-3.5 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                  mode === m.id ? 'bg-white text-black' : 'text-zinc-500 hover:text-zinc-200'
                }`}
              >
                {m.label}
              </button>
            ))}
          </div>

          {/* Right Compact Controls: Quality + More */}
          <div className="flex items-center gap-2">
            <div className="relative">
              <button
                type="button"
                onClick={() => setShowQualityMenu((v) => !v)}
                className="rounded-xl bg-black/55 backdrop-blur-xl border border-white/[0.09] hover:border-white/25 px-3 py-1.5 text-xs text-zinc-200 flex items-center gap-1.5 cursor-pointer transition"
              >
                <span>
                  {(mode === 'audio' ? AUDIO_QUALITIES : VIDEO_QUALITIES).find((q) => q.id === activePreset)?.label}
                </span>
                <ChevronDown className={`w-3 h-3 text-zinc-500 transition-transform ${showQualityMenu ? 'rotate-180' : ''}`} />
              </button>
              {showQualityMenu && (
                <>
                  <div className="fixed inset-0 z-10" onClick={() => setShowQualityMenu(false)} />
                  <div className="absolute right-0 mt-1.5 w-36 rounded-xl bg-[#0d0d0f] border border-zinc-800 p-1 shadow-2xl z-20 animate-in">
                    {(mode === 'audio' ? AUDIO_QUALITIES : VIDEO_QUALITIES).map((q) => (
                      <button
                        key={q.id}
                        type="button"
                        onClick={() => {
                          if (mode === 'audio') setAudioPreset(q.id)
                          else setVideoPreset(q.id)
                          setShowQualityMenu(false)
                        }}
                        className={`w-full px-2.5 py-1.5 rounded-lg text-left text-xs flex items-center justify-between transition cursor-pointer ${
                          activePreset === q.id
                            ? 'bg-white text-black font-medium'
                            : 'text-zinc-400 hover:text-white hover:bg-zinc-900'
                        }`}
                      >
                        <span>{q.label}</span>
                        {activePreset === q.id && <Check className="w-3 h-3" />}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </div>

            <button
              type="button"
              onClick={() => setShowMore((v) => !v)}
              className={`px-3 py-1.5 rounded-xl text-xs font-medium border flex items-center gap-1.5 transition cursor-pointer backdrop-blur-xl ${
                showMore
                  ? 'bg-white/15 border-white/25 text-white'
                  : 'bg-black/55 border-white/[0.09] text-zinc-400 hover:text-white hover:border-white/20'
              }`}
            >
              <SlidersHorizontal className="w-3 h-3" />
              more
            </button>
          </div>
        </div>

        {/* Subtle Backend Offline / Waking Hint */}
        {!connected && (
          <div className="mt-4 px-3.5 py-2.5 rounded-2xl surface flex flex-wrap items-center justify-between gap-2 text-xs text-zinc-400 animate-in">
            <div className="flex items-center gap-2">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-pulse shrink-0" />
              <span>
                {serverUrl?.includes('onrender.com') ? (
                  <>waking up cloud server... (first load takes ~30s on free tier)</>
                ) : (
                  <>
                    backend offline ({serverUrl || 'local'}) — run <code className="text-zinc-200 font-mono">./start.sh</code> or set a cloud server URL
                  </>
                )}
              </span>
            </div>
            {onOpenSettings && (
              <button
                type="button"
                onClick={onOpenSettings}
                className="text-white hover:underline underline-offset-2 font-medium cursor-pointer shrink-0"
              >
                configure server →
              </button>
            )}
          </div>
        )}

        {/* Collapsible Power-User Drawer (Hidden by Default) */}
        {showMore && (
          <div className="mt-3 p-4 rounded-2xl surface space-y-4 text-xs animate-in">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3 border-b border-zinc-900">
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setBatchMode((v) => !v)}
                  className={`px-2.5 py-1 rounded-lg border transition cursor-pointer ${
                    batchMode
                      ? 'bg-white text-black border-white font-medium'
                      : 'bg-zinc-950 border-zinc-800 text-zinc-400 hover:text-white'
                  }`}
                >
                  batch links
                </button>
                <button
                  type="button"
                  disabled={busy || !url.trim()}
                  onClick={() => runInspect('scan')}
                  className="px-2.5 py-1 rounded-lg bg-zinc-950 border border-zinc-800 text-zinc-400 hover:text-white disabled:opacity-40 transition cursor-pointer"
                >
                  deep scan page
                </button>
              </div>
              <select
                value={engine}
                onChange={(e) => setEngine(e.target.value)}
                className="rounded-lg bg-zinc-950 border border-zinc-800 px-2.5 py-1 text-zinc-300 focus:outline-none"
              >
                {ENGINES.map((eng) => (
                  <option key={eng.id} value={eng.id} className="bg-zinc-950">
                    {eng.label}
                  </option>
                ))}
              </select>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="space-y-2">
                <div className="text-[11px] text-zinc-500 font-medium">clip trim</div>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="text"
                    value={clipStart}
                    onChange={(e) => setClipStart(e.target.value)}
                    placeholder="start (0:30)"
                    className="rounded-lg bg-black border border-zinc-800 px-2.5 py-1.5 text-white placeholder-zinc-600 focus:outline-none focus:border-zinc-500"
                  />
                  <input
                    type="text"
                    value={clipEnd}
                    onChange={(e) => setClipEnd(e.target.value)}
                    placeholder="end (2:00)"
                    className="rounded-lg bg-black border border-zinc-800 px-2.5 py-1.5 text-white placeholder-zinc-600 focus:outline-none focus:border-zinc-500"
                  />
                </div>
              </div>

              <div className="space-y-2">
                <div className="text-[11px] text-zinc-500 font-medium">custom headers (hls / strict sites)</div>
                <div className="grid grid-cols-2 gap-2">
                  <input
                    type="text"
                    value={referer}
                    onChange={(e) => setReferer(e.target.value)}
                    placeholder="referer url"
                    className="rounded-lg bg-black border border-zinc-800 px-2.5 py-1.5 text-white placeholder-zinc-600 focus:outline-none focus:border-zinc-500"
                  />
                  <input
                    type="text"
                    value={userAgent}
                    onChange={(e) => setUserAgent(e.target.value)}
                    placeholder="user-agent"
                    className="rounded-lg bg-black border border-zinc-800 px-2.5 py-1.5 text-white placeholder-zinc-600 focus:outline-none focus:border-zinc-500"
                  />
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 pt-1 text-zinc-400">
              <label className="flex items-center gap-2 cursor-pointer hover:text-zinc-200">
                <input
                  type="checkbox"
                  checked={allowPlaylist}
                  onChange={(e) => setAllowPlaylist(e.target.checked)}
                  className="accent-white"
                />
                playlist
              </label>
              {allowPlaylist && (
                <input
                  type="text"
                  value={playlistItems}
                  onChange={(e) => setPlaylistItems(e.target.value)}
                  placeholder="items e.g. 1-10"
                  className="w-28 rounded-lg bg-black border border-zinc-800 px-2 py-1 text-white placeholder-zinc-600"
                />
              )}
              <label className="flex items-center gap-2 cursor-pointer hover:text-zinc-200">
                <input
                  type="checkbox"
                  checked={embedSubtitles}
                  onChange={(e) => setEmbedSubtitles(e.target.checked)}
                  className="accent-white"
                />
                subtitles
              </label>
              {embedSubtitles && (
                <input
                  type="text"
                  value={subtitleLangs}
                  onChange={(e) => setSubtitleLangs(e.target.value)}
                  placeholder="en"
                  className="w-16 rounded-lg bg-black border border-zinc-800 px-2 py-1 text-white"
                />
              )}
              <label className="flex items-center gap-2 cursor-pointer hover:text-zinc-200">
                <input
                  type="checkbox"
                  checked={sponsorblock}
                  onChange={(e) => setSponsorblock(e.target.checked)}
                  className="accent-white"
                />
                skip sponsors
              </label>
              <label className="flex items-center gap-2 cursor-pointer hover:text-zinc-200">
                <input
                  type="checkbox"
                  checked={embedMetadata}
                  onChange={(e) => setEmbedMetadata(e.target.checked)}
                  className="accent-white"
                />
                metadata
              </label>
              <label className="flex items-center gap-2 cursor-pointer hover:text-zinc-200">
                <input
                  type="checkbox"
                  checked={embedThumbnail}
                  onChange={(e) => setEmbedThumbnail(e.target.checked)}
                  className="accent-white"
                />
                cover art
              </label>
            </div>
          </div>
        )}

        {/* Error Banner */}
        {inspectError && (
          <div className="mt-4 px-4 py-3 rounded-2xl bg-zinc-950 border border-red-500/30 flex items-start justify-between gap-3 text-xs text-red-300 animate-in">
            <span className="break-words leading-relaxed">{inspectError}</span>
            <button onClick={() => setInspectError('')} className="text-zinc-500 hover:text-white shrink-0 cursor-pointer">
              <X className="w-3.5 h-3.5" />
            </button>
          </div>
        )}

        {/* Pick / Inspect Preview Card */}
        {inspectResult && (
          <div className="mt-4 p-4 rounded-2xl surface space-y-4 animate-in">
            <div className="flex gap-3.5">
              {inspectResult.thumbnail && (
                <img
                  src={inspectResult.thumbnail}
                  alt=""
                  className="w-28 h-16 object-cover rounded-xl bg-zinc-900 shrink-0"
                />
              )}
              <div className="flex-1 min-w-0">
                <div className="flex items-start justify-between gap-2">
                  <h3 className="text-sm font-medium text-white line-clamp-2 leading-snug">{inspectResult.title}</h3>
                  <button
                    type="button"
                    onClick={() => setInspectResult(null)}
                    className="text-zinc-500 hover:text-white p-0.5 cursor-pointer"
                  >
                    <X className="w-4 h-4" />
                  </button>
                </div>
                <div className="flex flex-wrap items-center gap-2 mt-1 text-[11px] text-zinc-500">
                  <span>{inspectResult.extractor}</span>
                  {inspectResult.uploader && <span>· {inspectResult.uploader}</span>}
                  {inspectResult.duration != null && (
                    <span className="tabular-nums">· {formatDuration(inspectResult.duration)}</span>
                  )}
                  {inspectResult.is_playlist && <span>· {inspectResult.playlist_count} items</span>}
                </div>
              </div>
            </div>

            {inspectResult.fallback_note && (
              <p className="text-xs text-zinc-400">{inspectResult.fallback_note}</p>
            )}

            {/* Format Picker List */}
            {inspectResult.formats?.length > 0 && (
              <div className="max-h-52 overflow-y-auto rounded-xl border border-zinc-900 divide-y divide-zinc-900 text-xs">
                {inspectResult.formats.map((f) => {
                  const expr = f.kind === 'video' ? `${f.format_id}+bestaudio/best` : f.format_id
                  const selected = selectedFormatId === expr
                  return (
                    <button
                      key={f.format_id}
                      type="button"
                      onClick={() => setSelectedFormatId(selected ? '' : expr)}
                      className={`w-full px-3 py-2 flex items-center justify-between gap-2 text-left transition cursor-pointer ${
                        selected ? 'bg-white text-black' : 'hover:bg-zinc-900/70 text-zinc-300'
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <span className="font-medium tabular-nums">
                          {f.resolution}
                          {f.fps ? ` ${Math.round(f.fps)}fps` : ''}
                        </span>
                        <span className={`uppercase font-mono text-[10px] ${selected ? 'text-black/70' : 'text-zinc-500'}`}>
                          {f.ext} · {[f.vcodec, f.acodec].filter(Boolean).join('/')}
                        </span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0 tabular-nums text-[11px]">
                        <span className={selected ? 'text-black/70' : 'text-zinc-500'}>
                          {f.filesize ? formatBytes(f.filesize) : f.tbr ? `${f.tbr}k` : ''}
                        </span>
                        {selected && <Check className="w-3.5 h-3.5" />}
                      </div>
                    </button>
                  )
                })}
              </div>
            )}

            {/* Deep Page Scan Streams */}
            {inspectResult.candidates?.length > 0 && (
              <div className="max-h-56 overflow-y-auto rounded-xl border border-zinc-900 divide-y divide-zinc-900 text-xs">
                {inspectResult.candidates.map((cand, i) => (
                  <div key={`${cand.url}-${i}`} className="px-3 py-2.5 flex items-center justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="text-zinc-200 font-medium flex items-center gap-2">
                        <span className="uppercase font-mono text-[10px] px-1.5 py-0.5 rounded bg-zinc-900 text-zinc-400">
                          {cand.type}
                        </span>
                        <span className="truncate">{cand.label}</span>
                      </div>
                      <div className="text-[11px] font-mono text-zinc-600 truncate mt-0.5">{cand.url}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() =>
                        enqueueSingle({
                          url: cand.url,
                          referer: cand.referer || inspectResult.url,
                          title: inspectResult.title,
                          keepInspect: true,
                        })
                      }
                      className="px-3 py-1.5 rounded-lg bg-white hover:bg-zinc-200 text-black font-medium shrink-0 cursor-pointer"
                    >
                      save
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* Playlist Items */}
            {inspectResult.is_playlist && inspectResult.entries?.length > 0 && (
              <div className="max-h-48 overflow-y-auto rounded-xl border border-zinc-900 divide-y divide-zinc-900 text-xs">
                {inspectResult.entries.map((item) => (
                  <div key={item.id} className="px-3 py-2 flex items-center justify-between gap-2">
                    <span className="text-zinc-600 font-mono w-5">{item.index}</span>
                    <span className="text-zinc-300 truncate flex-1">{item.title}</span>
                    {item.url && (
                      <button
                        type="button"
                        onClick={() =>
                          enqueueSingle({
                            url: item.url,
                            title: item.title,
                            allow_playlist: false,
                            keepInspect: true,
                          })
                        }
                        className="px-2.5 py-1 rounded-lg bg-zinc-900 hover:bg-white hover:text-black text-zinc-300 transition cursor-pointer"
                      >
                        save
                      </button>
                    )}
                  </div>
                ))}
              </div>
            )}

            {inspectResult.mode !== 'scan' && (
              <div className="flex items-center justify-end gap-2 pt-1">
                {inspectResult.gallery_dl_supported && inspectResult.mode !== 'gallery_dl' && (
                  <button
                    type="button"
                    onClick={() => enqueueSingle({ engine: 'gallery_dl' })}
                    className="px-3.5 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-zinc-300 text-xs font-medium cursor-pointer"
                  >
                    save via gallery-dl
                  </button>
                )}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    enqueueSingle({
                      engine: inspectResult.mode === 'gallery_dl' ? 'gallery_dl' : 'auto',
                    })
                  }
                  className="px-4 py-2 rounded-xl bg-white hover:bg-zinc-200 text-black text-xs font-semibold flex items-center gap-1.5 transition cursor-pointer"
                >
                  <Download className="w-3.5 h-3.5" />
                  {selectedFormatId ? 'save selected format' : `save (${activePreset.replace('_', ' ')})`}
                </button>
              </div>
            )}
          </div>
        )}

        {/* Compact Live Downloads Tray (Only visible when jobs exist!) */}
        {jobs.length > 0 && (
          <div className="mt-8 space-y-2.5 animate-in">
            <div className="flex items-center justify-between px-1">
              <span className="text-xs font-medium text-zinc-500">
                downloads <span className="tabular-nums text-zinc-600">({jobs.length})</span>
              </span>
              {jobs.some((j) => ['completed', 'failed', 'cancelled'].includes(j.status)) && (
                <button
                  type="button"
                  onClick={() => api.clearFinished().then(() => onNotify('cleared finished'))}
                  className="text-xs text-zinc-600 hover:text-zinc-300 transition cursor-pointer"
                >
                  clear finished
                </button>
              )}
            </div>

            <div className="space-y-2">
              {jobs.map((job) => {
                const isActive = ['queued', 'inspecting', 'downloading', 'merging'].includes(job.status)
                const relPath = relativePathFromJob(job)
                return (
                  <div
                    key={job.id}
                    className="relative overflow-hidden rounded-2xl surface px-3.5 py-3 transition hover:border-zinc-800"
                  >
                    <div className="flex items-center gap-3">
                      {job.thumbnail ? (
                        <img src={job.thumbnail} alt="" className="w-12 h-8 object-cover rounded-lg bg-zinc-900 shrink-0" />
                      ) : (
                        <div className="w-9 h-9 rounded-xl bg-zinc-900 flex items-center justify-center shrink-0 text-zinc-500">
                          {job.preset?.startsWith('audio_') ? (
                            <Music className="w-4 h-4" />
                          ) : (
                            <Film className="w-4 h-4" />
                          )}
                        </div>
                      )}

                      <div className="flex-1 min-w-0">
                        <div className="text-[13px] font-medium text-white truncate" title={job.title || job.url}>
                          {job.title || job.url}
                        </div>
                        <div className="flex flex-wrap items-center gap-1.5 mt-0.5 text-[11px] text-zinc-500 tabular-nums">
                          {isActive ? (
                            <>
                              <span className="text-zinc-300">{(job.progress || 0).toFixed(0)}%</span>
                              {job.speed ? <span>· {formatSpeed(job.speed)}</span> : null}
                              {job.eta ? <span>· {formatEta(job.eta)}</span> : null}
                              <span>· {job.status_detail || job.status}</span>
                            </>
                          ) : job.status === 'completed' ? (
                            <>
                              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                              <span className="text-zinc-400">saved</span>
                              {job.filesize ? <span>· {formatBytes(job.filesize)}</span> : null}
                              {job.extractor ? <span>· {job.extractor}</span> : null}
                            </>
                          ) : (
                            <>
                              <span className="w-1.5 h-1.5 rounded-full bg-red-500 shrink-0" />
                              <span className="text-red-400 break-words leading-relaxed">
                                {job.error || job.status}
                              </span>
                              {job.error?.toLowerCase().includes('extension') && onOpenSites && (
                                <button
                                  type="button"
                                  onClick={onOpenSites}
                                  className="text-white underline underline-offset-2 hover:text-zinc-300 cursor-pointer ml-1"
                                >
                                  open extension setup →
                                </button>
                              )}
                              {job.error?.toLowerCase().includes('cookies.txt') && onOpenSettings && (
                                <button
                                  type="button"
                                  onClick={onOpenSettings}
                                  className="text-white underline underline-offset-2 hover:text-zinc-300 cursor-pointer ml-1"
                                >
                                  open settings →
                                </button>
                              )}
                            </>
                          )}
                        </div>
                      </div>

                      <div className="flex items-center gap-1 shrink-0">
                        {isActive && (
                          <button
                            type="button"
                            onClick={() => api.cancelDownload(job.id)}
                            title="cancel"
                            className="p-1.5 rounded-lg text-zinc-500 hover:text-white hover:bg-zinc-900 transition cursor-pointer"
                          >
                            <X className="w-3.5 h-3.5" />
                          </button>
                        )}
                        {['failed', 'cancelled'].includes(job.status) && (
                          <button
                            type="button"
                            onClick={() => api.retryDownload(job.id)}
                            title="retry"
                            className="p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-900 transition cursor-pointer"
                          >
                            <RotateCcw className="w-3.5 h-3.5" />
                          </button>
                        )}
                        {job.status === 'completed' && relPath && (
                          <>
                            <a
                              href={api.fileUrl(relPath, true)}
                              download={job.filename || undefined}
                              title="download to device"
                              className="px-2.5 py-1 rounded-lg bg-white hover:bg-zinc-200 text-black text-[11px] font-semibold flex items-center gap-1 transition"
                            >
                              <Download className="w-3 h-3" /> save
                            </a>
                            <button
                              type="button"
                              onClick={() => api.openFolder(relPath)}
                              title="open in folder"
                              className="hidden sm:inline-flex p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-900 transition cursor-pointer"
                            >
                              <FolderOpen className="w-3.5 h-3.5" />
                            </button>
                          </>
                        )}
                        {!isActive && (
                          <button
                            type="button"
                            onClick={async () => {
                              await api.deleteDownload(job.id, false)
                              onRefreshLibrary?.()
                            }}
                            title="dismiss"
                            className="p-1.5 rounded-lg text-zinc-600 hover:text-zinc-300 hover:bg-zinc-900 transition cursor-pointer"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                    </div>

                    {/* Razor-Thin White Progress Line */}
                    {isActive && (
                      <div className="absolute bottom-0 inset-x-0 h-[2px] bg-zinc-900">
                        <div
                          className={`h-full bg-white transition-all duration-300 ${
                            job.status === 'merging' ? 'animate-pulse' : ''
                          }`}
                          style={{ width: `${Math.max(job.progress || 0, 4)}%` }}
                        />
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          </div>
        )}
      </div>

      {/* Whisper-Quiet Footer */}
      <footer className="mt-10 text-center text-[11px] text-zinc-600 flex flex-wrap items-center justify-center gap-x-3 gap-y-1">
        <button
          type="button"
          onClick={() => api.openFolder().then((r) => onNotify(r.opened ? 'opened download folder' : r.path))}
          className="hover:text-zinc-300 transition font-mono cursor-pointer"
          title={downloadDir}
        >
          saving to {shortDir}
        </button>
        <span className="text-zinc-800">·</span>
        <span>yt-dlp + gallery-dl + ffmpeg</span>
      </footer>
    </div>
  )
}
