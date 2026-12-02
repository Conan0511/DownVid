import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Download, Folder, Compass, Settings, FolderOpen } from 'lucide-react'
import { api, getApiBase, getEventsUrl, setApiBase } from './api'
import DownloadPanel from './components/DownloadPanel'
import LibraryPanel from './components/LibraryPanel'
import CaptureSitesPanel from './components/CaptureSitesPanel'
import SettingsPanel from './components/SettingsPanel'

export default function App() {
  const [tab, setTab] = useState('download')
  const [jobs, setJobs] = useState([])
  const [libraryFiles, setLibraryFiles] = useState([])
  const [libraryLoading, setLibraryLoading] = useState(false)
  const [settings, setSettings] = useState(null)
  const [hasCookiesFile, setHasCookiesFile] = useState(false)
  const [health, setHealth] = useState(null)
  const [sseConnected, setSseConnected] = useState(false)
  const [serverEpoch, setServerEpoch] = useState(0)
  const [autoBrowserDownload, setAutoBrowserDownload] = useState(() => {
    const saved = localStorage.getItem('downvid_auto_browser_dl')
    if (saved !== null) return saved === 'true'
    // Auto-enable browser saving on mobile devices so files go straight to phone Downloads/Files
    if (typeof navigator !== 'undefined' && /Android|iPhone|iPad|iPod|Mobile/i.test(navigator.userAgent)) {
      return true
    }
    return false
  })
  const [toast, setToast] = useState(null)
  const triggeredDownloadsRef = useRef(new Set())
  const downloadDirRef = useRef('')

  const notify = useCallback((message, type = 'success') => {
    setToast({ message, type, id: Date.now() })
  }, [])

  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 3200)
    return () => clearTimeout(t)
  }, [toast])

  const loadLibrary = useCallback(async () => {
    setLibraryLoading(true)
    try {
      const res = await api.listLibrary()
      setLibraryFiles(res.files || [])
    } catch {
      // ignore
    } finally {
      setLibraryLoading(false)
    }
  }, [])

  const loadInitial = useCallback(async () => {
    try {
      const [h, s, d] = await Promise.all([api.health(), api.getSettings(), api.listDownloads()])
      setHealth(h)
      setSettings(s.settings)
      setHasCookiesFile(Boolean(s.has_cookies_file))
      setJobs(d.jobs || [])
      if (h.cloud_mode && localStorage.getItem('downvid_auto_browser_dl') === null) {
        setAutoBrowserDownload(true)
      }
      // Mark already-completed jobs so we don't auto-download old history on page load
      for (const j of d.jobs || []) {
        if (j.status === 'completed') triggeredDownloadsRef.current.add(j.id)
      }
    } catch {
      setHealth(null)
    }
    loadLibrary()
  }, [loadLibrary])

  useEffect(() => {
    loadInitial()
  }, [loadInitial, serverEpoch])

  useEffect(() => {
    const es = new EventSource(getEventsUrl())
    es.onopen = () => setSseConnected(true)
    es.onerror = () => setSseConnected(false)
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data)
        if (msg.event === 'snapshot' && Array.isArray(msg.jobs)) {
          setJobs(msg.jobs)
          for (const j of msg.jobs) {
            if (j.status === 'completed') triggeredDownloadsRef.current.add(j.id)
          }
        } else if (msg.event === 'job_update' && msg.job) {
          setJobs((prev) => {
            const exists = prev.some((j) => j.id === msg.job.id)
            if (exists) return prev.map((j) => (j.id === msg.job.id ? msg.job : j))
            return [msg.job, ...prev]
          })
          if (msg.job.status === 'completed') {
            loadLibrary()
            if (autoBrowserDownload && !triggeredDownloadsRef.current.has(msg.job.id)) {
              triggeredDownloadsRef.current.add(msg.job.id)
              const root = (downloadDirRef.current || '').replace(/\/+$/, '')
              const rel =
                msg.job.filepath && root && msg.job.filepath.startsWith(root + '/')
                  ? msg.job.filepath.slice(root.length + 1)
                  : msg.job.filename || ''
              if (rel) {
                const a = document.createElement('a')
                a.href = api.fileUrl(rel, true)
                a.download = msg.job.filename || ''
                document.body.appendChild(a)
                a.click()
                a.remove()
              }
            }
          }
        } else if (msg.event === 'job_deleted' && msg.job_id) {
          setJobs((prev) => prev.filter((j) => j.id !== msg.job_id))
        }
      } catch {
        // ignore
      }
    }
    return () => es.close()
  }, [loadLibrary, serverEpoch, autoBrowserDownload])

  const activeCount = jobs.filter((j) => ['queued', 'inspecting', 'downloading', 'merging'].includes(j.status)).length
  const downloadDir = settings?.download_dir || health?.download_dir || ''
  downloadDirRef.current = downloadDir

  const handleServerChange = (newUrl) => {
    setApiBase(newUrl)
    setServerEpoch((e) => e + 1)
    notify(newUrl ? `connecting to ${newUrl}` : 'reset to default server')
  }

  const handleToggleAutoBrowserDownload = (val) => {
    setAutoBrowserDownload(val)
    localStorage.setItem('downvid_auto_browser_dl', String(val))
    notify(val ? 'auto-download to browser enabled' : 'auto-download to browser disabled')
  }

  const navItems = [
    { id: 'download', label: 'save', icon: Download, badge: activeCount || null },
    { id: 'library', label: 'files', icon: Folder, badge: libraryFiles.length || null },
    { id: 'capture', label: 'sites', icon: Compass },
    { id: 'settings', label: 'settings', icon: Settings },
  ]

  return (
    <div className="relative min-h-screen bg-black text-white flex flex-col md:flex-row">
      {/* Moving White Gradient Background */}
      <div className="bg-aurora-layer" aria-hidden="true">
        <div className="bg-orb bg-orb-1" />
        <div className="bg-orb bg-orb-2" />
        <div className="bg-orb bg-orb-3" />
        <div className="bg-sheen" />
      </div>

      {/* Seamless Translucent Left Rail (Desktop) */}
      <aside className="relative z-10 hidden md:flex flex-col items-center justify-between w-[84px] shrink-0 bg-gradient-to-r from-white/[0.06] via-white/[0.02] to-transparent py-5 sticky top-0 h-screen select-none">
        {/* Top Minimal Brand */}
        <button
          type="button"
          onClick={() => setTab('download')}
          title={sseConnected ? 'DownVid · connected' : 'DownVid · reconnecting'}
          className="relative w-10 h-10 rounded-xl bg-white text-black flex items-center justify-center shadow-[0_0_24px_rgba(255,255,255,0.22)] hover:opacity-90 active:scale-95 transition cursor-pointer"
        >
          <svg viewBox="0 0 24 24" className="w-5 h-5" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 4v12" />
            <path d="m7 11 5 5 5-5" />
            <path d="M5 20h14" />
          </svg>
          <span
            className={`absolute -top-0.5 -right-0.5 w-2.5 h-2.5 rounded-full border-2 border-black ${
              sseConnected ? 'bg-emerald-400' : 'bg-zinc-600'
            }`}
          />
        </button>

        {/* Center Nav Items */}
        <nav className="flex flex-col items-center gap-1.5 p-1.5 rounded-2xl bg-gradient-to-b from-white/[0.07] to-white/[0.02] border border-white/[0.09] backdrop-blur-xl shadow-[0_8px_32px_rgba(0,0,0,0.35)]">
          {navItems.map((item) => {
            const Icon = item.icon
            const active = tab === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`relative w-12 py-2.5 rounded-xl flex flex-col items-center justify-center gap-1 transition cursor-pointer ${
                  active
                    ? 'bg-gradient-to-b from-white/[0.22] to-white/[0.10] text-white border border-white/[0.18] shadow-[inset_0_1px_0_rgba(255,255,255,0.25)]'
                    : 'text-zinc-400 hover:text-white hover:bg-white/[0.06] border border-transparent'
                }`}
              >
                <Icon className="w-[17px] h-[17px]" strokeWidth={active ? 2.2 : 1.8} />
                <span className="text-[10px] font-medium tracking-tight">{item.label}</span>
                {item.badge != null && (
                  <span className="absolute top-1 right-1.5 min-w-[15px] h-[15px] px-1 rounded-full bg-white text-black text-[9px] font-semibold flex items-center justify-center tabular-nums">
                    {item.badge > 99 ? '99+' : item.badge}
                  </span>
                )}
              </button>
            )
          })}
        </nav>

        {/* Bottom Open Folder Shortcut */}
        <button
          type="button"
          onClick={() =>
            api.openFolder().then((r) => notify(r.opened ? 'opened download folder' : r.path))
          }
          title={downloadDir ? `Open ${downloadDir}` : 'Open download folder'}
          className="w-11 h-11 rounded-xl text-zinc-400 hover:text-white hover:bg-white/[0.08] border border-transparent hover:border-white/[0.10] flex items-center justify-center transition cursor-pointer"
        >
          <FolderOpen className="w-[18px] h-[18px]" strokeWidth={1.8} />
        </button>
      </aside>

      {/* Main Content Canvas */}
      <main className="relative z-10 flex-1 min-w-0 flex flex-col pb-20 md:pb-0">
        {tab === 'download' && (
          <DownloadPanel
            jobs={jobs}
            settings={settings}
            downloadDir={downloadDir}
            connected={sseConnected}
            serverUrl={getApiBase()}
            onNotify={notify}
            onRefreshLibrary={loadLibrary}
            onOpenSites={() => setTab('capture')}
            onOpenSettings={() => setTab('settings')}
          />
        )}
        {tab === 'library' && (
          <LibraryPanel
            files={libraryFiles}
            downloadDir={downloadDir}
            loading={libraryLoading}
            onRefresh={loadLibrary}
            onNotify={notify}
          />
        )}
        {tab === 'capture' && <CaptureSitesPanel onNotify={notify} />}
        {tab === 'settings' && (
          <SettingsPanel
            settings={settings}
            health={health}
            connected={sseConnected}
            serverUrl={getApiBase()}
            autoBrowserDownload={autoBrowserDownload}
            onServerChange={handleServerChange}
            onToggleAutoBrowserDownload={handleToggleAutoBrowserDownload}
            hasCookiesFile={hasCookiesFile}
            onSaved={(newSettings, cookiesFlag) => {
              setSettings(newSettings)
              if (cookiesFlag !== undefined) setHasCookiesFile(cookiesFlag)
              loadLibrary()
            }}
            onNotify={notify}
          />
        )}
      </main>

      {/* Mobile Bottom Dock */}
      <nav className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t border-white/[0.10] bg-gradient-to-t from-white/[0.08] via-black/50 to-white/[0.03] backdrop-blur-xl px-3 py-2 flex items-center justify-around">
        {navItems.map((item) => {
          const Icon = item.icon
          const active = tab === item.id
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`relative px-4 py-1.5 rounded-xl flex flex-col items-center gap-0.5 transition ${
                active ? 'text-white bg-zinc-900' : 'text-zinc-500'
              }`}
            >
              <Icon className="w-4 h-4" />
              <span className="text-[10px] font-medium">{item.label}</span>
              {item.badge != null && (
                <span className="absolute -top-0.5 right-2 min-w-[14px] h-3.5 px-1 rounded-full bg-white text-black text-[9px] font-semibold flex items-center justify-center tabular-nums">
                  {item.badge}
                </span>
              )}
            </button>
          )
        })}
      </nav>

      {/* Minimal Floating Toast */}
      {toast && (
        <div className="fixed bottom-16 md:bottom-6 left-1/2 -translate-x-1/2 z-50 animate-in">
          <div
            className={`px-4 py-2 rounded-full text-xs font-medium shadow-2xl flex items-center gap-2 border ${
              toast.type === 'error'
                ? 'bg-zinc-950 border-red-500/40 text-red-300'
                : 'bg-white border-white text-black'
            }`}
          >
            {toast.type === 'error' && <span className="w-1.5 h-1.5 rounded-full bg-red-500" />}
            <span>{toast.message}</span>
          </div>
        </div>
      )}
    </div>
  )
}
