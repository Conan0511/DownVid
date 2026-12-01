import React, { useCallback, useEffect, useState } from 'react'
import { Download, Folder, Compass, Settings, FolderOpen } from 'lucide-react'
import { api } from './api'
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
  const [toast, setToast] = useState(null)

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
    } catch {
      // ignore
    }
    loadLibrary()
  }, [loadLibrary])

  useEffect(() => {
    loadInitial()
  }, [loadInitial])

  useEffect(() => {
    const es = new EventSource('/api/events')
    es.onopen = () => setSseConnected(true)
    es.onerror = () => setSseConnected(false)
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data)
        if (msg.event === 'snapshot' && Array.isArray(msg.jobs)) {
          setJobs(msg.jobs)
        } else if (msg.event === 'job_update' && msg.job) {
          setJobs((prev) => {
            const exists = prev.some((j) => j.id === msg.job.id)
            if (exists) return prev.map((j) => (j.id === msg.job.id ? msg.job : j))
            return [msg.job, ...prev]
          })
          if (msg.job.status === 'completed') {
            loadLibrary()
          }
        } else if (msg.event === 'job_deleted' && msg.job_id) {
          setJobs((prev) => prev.filter((j) => j.id !== msg.job_id))
        }
      } catch {
        // ignore
      }
    }
    return () => es.close()
  }, [loadLibrary])

  const activeCount = jobs.filter((j) => ['queued', 'inspecting', 'downloading', 'merging'].includes(j.status)).length
  const downloadDir = settings?.download_dir || health?.download_dir || ''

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

      {/* Slim Left Icon Rail (Desktop) */}
      <aside className="relative z-10 hidden md:flex flex-col items-center justify-between w-[76px] shrink-0 border-r border-white/[0.08] bg-black/55 backdrop-blur-xl py-5 sticky top-0 h-screen select-none">
        {/* Top Minimal Brand */}
        <button
          type="button"
          onClick={() => setTab('download')}
          title={sseConnected ? 'DownVid · connected' : 'DownVid · reconnecting'}
          className="relative w-10 h-10 rounded-xl bg-white text-black flex items-center justify-center hover:opacity-90 active:scale-95 transition cursor-pointer"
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
        <nav className="flex flex-col items-center gap-1.5">
          {navItems.map((item) => {
            const Icon = item.icon
            const active = tab === item.id
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`relative w-14 py-2.5 rounded-xl flex flex-col items-center justify-center gap-1 transition cursor-pointer ${
                  active
                    ? 'bg-zinc-900 text-white'
                    : 'text-zinc-500 hover:text-zinc-200 hover:bg-zinc-950'
                }`}
              >
                <Icon className="w-[18px] h-[18px]" strokeWidth={active ? 2.2 : 1.8} />
                <span className="text-[10px] font-medium tracking-tight">{item.label}</span>
                {item.badge != null && (
                  <span className="absolute top-1.5 right-2 min-w-[16px] h-4 px-1 rounded-full bg-white text-black text-[9px] font-semibold flex items-center justify-center tabular-nums">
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
          className="w-11 h-11 rounded-xl text-zinc-500 hover:text-white hover:bg-zinc-900 flex items-center justify-center transition cursor-pointer"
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
            onNotify={notify}
            onRefreshLibrary={loadLibrary}
            onOpenSites={() => setTab('capture')}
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
      <nav className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t border-zinc-900 bg-black/95 backdrop-blur-md px-3 py-2 flex items-center justify-around">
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
