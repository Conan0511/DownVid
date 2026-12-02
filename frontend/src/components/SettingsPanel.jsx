import React, { useEffect, useState } from 'react'
import { FolderOpen, Upload, Trash2, RefreshCw } from 'lucide-react'
import { api } from '../api'

const BROWSER_OPTIONS = [
  { id: '', label: 'none' },
  { id: 'chrome', label: 'chrome' },
  { id: 'firefox', label: 'firefox' },
  { id: 'brave', label: 'brave' },
  { id: 'chromium', label: 'chromium' },
  { id: 'edge', label: 'edge' },
  { id: 'vivaldi', label: 'vivaldi' },
  { id: 'opera', label: 'opera' },
]

function Toggle({ checked, onChange }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      data-checked={checked ? 'true' : 'false'}
      onClick={() => onChange(!checked)}
      className="toggle-track"
    >
      <span className="toggle-thumb" />
    </button>
  )
}

export default function SettingsPanel({
  settings,
  health,
  connected,
  serverUrl,
  autoBrowserDownload,
  onServerChange,
  onToggleAutoBrowserDownload,
  hasCookiesFile,
  onSaved,
  onNotify,
}) {
  const [form, setForm] = useState(settings || {})
  const [serverInput, setServerInput] = useState(serverUrl || '')
  const [saving, setSaving] = useState(false)
  const [updatingEngine, setUpdatingEngine] = useState(false)
  const [updateOutput, setUpdateOutput] = useState('')

  useEffect(() => {
    setServerInput(serverUrl || '')
  }, [serverUrl])

  useEffect(() => {
    if (settings) setForm(settings)
  }, [settings])

  const savePatch = async (nextForm) => {
    setForm(nextForm)
    setSaving(true)
    try {
      const res = await api.updateSettings(nextForm)
      onSaved(res.settings)
      onNotify('saved')
    } catch (err) {
      onNotify(err.message, 'error')
    } finally {
      setSaving(false)
    }
  }

  const handleSaveSubmit = (e) => {
    e.preventDefault()
    savePatch(form)
  }

  const handleCookiesUpload = async (e) => {
    const file = e.target.files?.[0]
    if (!file) return
    try {
      await api.uploadCookies(file)
      onSaved(form, true)
      onNotify('cookies.txt uploaded')
    } catch (err) {
      onNotify(err.message, 'error')
    } finally {
      e.target.value = ''
    }
  }

  const handleCookiesDelete = async () => {
    try {
      await api.deleteCookies()
      onSaved(form, false)
      onNotify('cookies.txt removed')
    } catch (err) {
      onNotify(err.message, 'error')
    }
  }

  const handleUpdateEngine = async () => {
    setUpdatingEngine(true)
    setUpdateOutput('')
    try {
      const res = await api.updateEngine()
      setUpdateOutput(res.note ? `${res.note}\n\n${res.output}` : res.output || res.error)
      onNotify(res.ok ? 'engines updated — restart to apply' : 'update failed', res.ok ? 'success' : 'error')
    } catch (err) {
      onNotify(err.message, 'error')
    } finally {
      setUpdatingEngine(false)
    }
  }

  return (
    <div className="w-full max-w-2xl mx-auto px-4 sm:px-8 py-10 space-y-8 animate-in">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-semibold tracking-[-0.02em] text-white">settings</h2>
          <p className="text-xs text-zinc-500 mt-1">local folder, defaults, cookies &amp; engines</p>
        </div>
        <button
          type="button"
          disabled={saving}
          onClick={handleSaveSubmit}
          className="px-4 py-2 rounded-xl bg-white hover:bg-zinc-200 disabled:opacity-50 text-black text-xs font-semibold transition cursor-pointer"
        >
          {saving ? 'saving...' : 'save changes'}
        </button>
      </div>

      {/* Server Connection Group (GitHub Pages / Cloud / Local) */}
      <section className="space-y-2.5">
        <div className="flex items-center justify-between px-1">
          <span className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">server connection</span>
          <span className="text-[11px] flex items-center gap-1.5 text-zinc-400">
            <span className={`w-1.5 h-1.5 rounded-full ${connected ? 'bg-emerald-400' : 'bg-amber-400'}`} />
            {connected ? 'connected' : 'offline'}
          </span>
        </div>
        <div className="rounded-2xl surface divide-y divide-zinc-900">
          <div className="p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-zinc-200">backend api url</span>
              <div className="flex items-center gap-2 text-[11px]">
                <button
                  type="button"
                  onClick={() => {
                    setServerInput('http://127.0.0.1:8000')
                    onServerChange?.('http://127.0.0.1:8000')
                  }}
                  className="text-zinc-400 hover:text-white transition cursor-pointer"
                >
                  local (127.0.0.1:8000)
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setServerInput('')
                    onServerChange?.('')
                  }}
                  className="text-zinc-500 hover:text-white transition cursor-pointer"
                >
                  same origin
                </button>
              </div>
            </div>
            <div className="flex gap-2">
              <input
                type="url"
                value={serverInput}
                onChange={(e) => setServerInput(e.target.value)}
                placeholder="https://your-downvid.onrender.com or http://127.0.0.1:8000"
                className="flex-1 rounded-xl bg-black border border-zinc-800 focus:border-zinc-500 px-3 py-2 text-xs font-mono text-white placeholder-zinc-600 focus:outline-none"
              />
              <button
                type="button"
                onClick={() => onServerChange?.(serverInput)}
                className="px-3.5 py-2 rounded-xl bg-white hover:bg-zinc-200 text-black text-xs font-semibold transition cursor-pointer shrink-0"
              >
                connect
              </button>
            </div>
          </div>

          <div className="p-4 flex items-center justify-between gap-4">
            <div>
              <div className="text-xs font-medium text-zinc-200">auto-download to browser</div>
              <div className="text-[11px] text-zinc-500">
                automatically save completed files through your browser (great for cloud / remote hosting)
              </div>
            </div>
            <Toggle
              checked={Boolean(autoBrowserDownload)}
              onChange={(v) => onToggleAutoBrowserDownload?.(v)}
            />
          </div>
        </div>
      </section>

      {/* Storage Group */}
      <section className="space-y-2.5">
        <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500 px-1">storage</div>
        <div className="rounded-2xl surface divide-y divide-zinc-900">
          <div className="p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-zinc-200">download folder</span>
              <div className="flex items-center gap-2 text-[11px]">
                {health?.home_downloads_dir && (
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, download_dir: health.home_downloads_dir })}
                    className="text-zinc-400 hover:text-white transition cursor-pointer"
                  >
                    ~/Downloads/DownVid
                  </button>
                )}
                {health?.project_downloads_dir && (
                  <button
                    type="button"
                    onClick={() => setForm({ ...form, download_dir: health.project_downloads_dir })}
                    className="text-zinc-500 hover:text-white transition cursor-pointer"
                  >
                    ./downloads
                  </button>
                )}
              </div>
            </div>
            <div className="flex gap-2">
              <input
                type="text"
                value={form.download_dir || ''}
                onChange={(e) => setForm({ ...form, download_dir: e.target.value })}
                className="flex-1 rounded-xl bg-black border border-zinc-800 focus:border-zinc-500 px-3 py-2 text-xs font-mono text-white focus:outline-none"
              />
              <button
                type="button"
                onClick={() => api.openFolder()}
                className="px-3 py-2 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-zinc-300 text-xs flex items-center gap-1.5 transition cursor-pointer"
              >
                <FolderOpen className="w-3.5 h-3.5" /> open
              </button>
            </div>
          </div>

          <div className="p-4 flex items-center justify-between gap-4">
            <div>
              <div className="text-xs font-medium text-zinc-200">organize by website</div>
              <div className="text-[11px] text-zinc-500">put files into subfolders named after the source site</div>
            </div>
            <Toggle
              checked={Boolean(form.subfolder_by_site)}
              onChange={(v) => savePatch({ ...form, subfolder_by_site: v })}
            />
          </div>

          <div className="p-4 space-y-1.5">
            <div className="text-xs font-medium text-zinc-200">filename template</div>
            <input
              type="text"
              value={form.filename_template || ''}
              onChange={(e) => setForm({ ...form, filename_template: e.target.value })}
              className="w-full rounded-xl bg-black border border-zinc-800 focus:border-zinc-500 px-3 py-2 text-xs font-mono text-zinc-300 focus:outline-none"
            />
          </div>
        </div>
      </section>

      {/* Defaults Group */}
      <section className="space-y-2.5">
        <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500 px-1">behavior</div>
        <div className="rounded-2xl surface divide-y divide-zinc-900">
          <div className="p-4 flex items-center justify-between gap-4">
            <div>
              <div className="text-xs font-medium text-zinc-200">concurrent downloads</div>
              <div className="text-[11px] text-zinc-500">parallel workers (takes effect after restart)</div>
            </div>
            <div className="flex items-center gap-3">
              <input
                type="range"
                min={1}
                max={6}
                value={form.max_concurrent || 3}
                onChange={(e) => setForm({ ...form, max_concurrent: Number(e.target.value) })}
                className="w-24 accent-white"
              />
              <span className="text-xs font-mono text-white w-4 text-right tabular-nums">{form.max_concurrent || 3}</span>
            </div>
          </div>

          {[
            { key: 'embed_metadata', title: 'embed metadata', desc: 'include title, artist, and chapters' },
            { key: 'embed_thumbnail', title: 'embed cover art', desc: 'attach video thumbnail to saved file' },
            { key: 'embed_subtitles', title: 'embed subtitles', desc: 'include available subtitles automatically' },
            { key: 'sponsorblock', title: 'skip sponsors', desc: 'remove sponsor segments via SponsorBlock' },
          ].map((item) => (
            <div key={item.key} className="p-4 flex items-center justify-between gap-4">
              <div>
                <div className="text-xs font-medium text-zinc-200">{item.title}</div>
                <div className="text-[11px] text-zinc-500">{item.desc}</div>
              </div>
              <Toggle
                checked={Boolean(form[item.key])}
                onChange={(v) => savePatch({ ...form, [item.key]: v })}
              />
            </div>
          ))}
        </div>
      </section>

      {/* Cookies Group */}
      <section className="space-y-2.5">
        <div className="text-[11px] font-medium uppercase tracking-wider text-zinc-500 px-1">authentication</div>
        <div className="rounded-2xl surface divide-y divide-zinc-900">
          <div className="p-4 flex items-center justify-between gap-4">
            <div>
              <div className="text-xs font-medium text-zinc-200">browser cookies</div>
              <div className="text-[11px] text-zinc-500">for age-restricted or signed-in videos</div>
            </div>
            <select
              value={form.cookies_browser || ''}
              onChange={(e) => savePatch({ ...form, cookies_browser: e.target.value })}
              className="rounded-xl bg-black border border-zinc-800 px-3 py-1.5 text-xs text-white focus:outline-none"
            >
              {BROWSER_OPTIONS.map((b) => (
                <option key={b.id} value={b.id} className="bg-zinc-950">
                  {b.label}
                </option>
              ))}
            </select>
          </div>

          <div className="p-4 flex items-center justify-between gap-4">
            <div>
              <div className="text-xs font-medium text-zinc-200">cookies.txt file</div>
              <div className="text-[11px] text-zinc-500">
                {hasCookiesFile ? 'active — overrides browser selection' : 'optional netscape format'}
              </div>
            </div>
            <div className="flex items-center gap-2">
              <label className="px-3 py-1.5 rounded-xl bg-zinc-900 hover:bg-zinc-800 text-zinc-200 text-xs flex items-center gap-1.5 cursor-pointer transition">
                <Upload className="w-3.5 h-3.5" />
                {hasCookiesFile ? 'replace' : 'upload'}
                <input type="file" accept=".txt" onChange={handleCookiesUpload} className="hidden" />
              </label>
              {hasCookiesFile && (
                <button
                  type="button"
                  onClick={handleCookiesDelete}
                  className="p-1.5 rounded-lg text-zinc-500 hover:text-red-400 transition cursor-pointer"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
              )}
            </div>
          </div>
        </div>
      </section>

      {/* Engines Group */}
      <section className="space-y-2.5">
        <div className="flex items-center justify-between px-1">
          <span className="text-[11px] font-medium uppercase tracking-wider text-zinc-500">engines</span>
          <button
            type="button"
            disabled={updatingEngine}
            onClick={handleUpdateEngine}
            className="text-xs text-zinc-400 hover:text-white flex items-center gap-1.5 transition cursor-pointer"
          >
            <RefreshCw className={`w-3 h-3 ${updatingEngine ? 'animate-spin' : ''}`} />
            {updatingEngine ? 'updating...' : 'update engines'}
          </button>
        </div>

        <div className="rounded-2xl surface grid grid-cols-2 sm:grid-cols-5 divide-y sm:divide-y-0 sm:divide-x divide-zinc-900 text-xs">
          <div className="p-3.5">
            <div className="text-[11px] text-zinc-500">yt-dlp</div>
            <div className="font-mono text-white mt-0.5">{health?.versions?.yt_dlp || '—'}</div>
          </div>
          <div className="p-3.5">
            <div className="text-[11px] text-zinc-500">gallery-dl</div>
            <div className="font-mono text-white mt-0.5">{health?.versions?.gallery_dl || '—'}</div>
          </div>
          <div className="p-3.5">
            <div className="text-[11px] text-zinc-500">browser</div>
            <div className="font-mono text-white mt-0.5">{health?.versions?.playwright || '—'}</div>
          </div>
          <div className="p-3.5">
            <div className="text-[11px] text-zinc-500">ffmpeg</div>
            <div className="font-mono text-white mt-0.5 truncate" title={health?.versions?.ffmpeg}>
              {health?.versions?.ffmpeg?.replace('ffmpeg version ', '') || '—'}
            </div>
          </div>
          <div className="p-3.5">
            <div className="text-[11px] text-zinc-500">python</div>
            <div className="font-mono text-white mt-0.5">{health?.versions?.python || '—'}</div>
          </div>
        </div>

        {updateOutput && (
          <pre className="p-3.5 rounded-2xl surface text-[11px] font-mono text-zinc-400 overflow-x-auto max-h-44 whitespace-pre-wrap">
            {updateOutput}
          </pre>
        )}
      </section>
    </div>
  )
}
