const STORAGE_KEY = 'downvid_server_url'

export function isStaticPagesHost() {
  if (typeof window === 'undefined') return false
  return window.location.hostname.endsWith('.github.io')
}

export function getApiBase() {
  if (typeof window === 'undefined') return ''
  const saved = (localStorage.getItem(STORAGE_KEY) || '').trim().replace(/\/+$/, '')
  if (saved) return saved
  const envBase = (import.meta.env.VITE_API_BASE || '').trim().replace(/\/+$/, '')
  if (envBase) return envBase
  // On static GitHub Pages, default to local ./start.sh server unless user points to a cloud backend
  if (isStaticPagesHost()) return 'http://127.0.0.1:8000'
  return ''
}

export function setApiBase(url) {
  const cleaned = (url || '').trim().replace(/\/+$/, '')
  if (!cleaned) {
    localStorage.removeItem(STORAGE_KEY)
  } else {
    localStorage.setItem(STORAGE_KEY, cleaned)
  }
}

export function getEventsUrl() {
  return `${getApiBase()}/api/events`
}

async function request(path, options = {}) {
  const res = await fetch(`${getApiBase()}${path}`, {
    headers: {
      ...(options.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(options.headers || {}),
    },
    ...options,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(data.detail || data.message || `Request failed (${res.status})`)
  }
  return data
}

export const api = {
  health: () => request('/api/health'),
  inspect: (payload) => request('/api/inspect', { method: 'POST', body: JSON.stringify(payload) }),
  scan: (payload) => request('/api/scan', { method: 'POST', body: JSON.stringify(payload) }),
  listDownloads: () => request('/api/downloads'),
  enqueueDownload: (payload) => request('/api/downloads', { method: 'POST', body: JSON.stringify(payload) }),
  enqueueBatch: (payload) => request('/api/downloads/batch', { method: 'POST', body: JSON.stringify(payload) }),
  cancelDownload: (id) => request(`/api/downloads/${id}/cancel`, { method: 'POST' }),
  retryDownload: (id) => request(`/api/downloads/${id}/retry`, { method: 'POST' }),
  deleteDownload: (id, deleteFile = false) =>
    request(`/api/downloads/${id}?delete_file=${deleteFile ? 'true' : 'false'}`, { method: 'DELETE' }),
  clearFinished: () => request('/api/downloads/clear', { method: 'POST' }),
  listLibrary: () => request('/api/library'),
  deleteLibraryFile: (relPath) => request(`/api/files/${encodeURIComponent(relPath).replace(/%2F/g, '/')}`, { method: 'DELETE' }),
  openFolder: (subpath = '') =>
    request(`/api/open-folder${subpath ? `?subpath=${encodeURIComponent(subpath)}` : ''}`, { method: 'POST' }),
  getSettings: () => request('/api/settings'),
  updateSettings: (patch) => request('/api/settings', { method: 'PUT', body: JSON.stringify(patch) }),
  uploadCookies: (file) => {
    const fd = new FormData()
    fd.append('file', file)
    return request('/api/cookies', { method: 'POST', body: fd })
  },
  deleteCookies: () => request('/api/cookies', { method: 'DELETE' }),
  listSites: (q = '', limit = 200) => request(`/api/sites?q=${encodeURIComponent(q)}&limit=${limit}`),
  updateEngine: () => request('/api/update-engine', { method: 'POST' }),
  fileUrl: (relPath, download = false) => {
    const encoded = relPath.split('/').map(encodeURIComponent).join('/')
    return `${getApiBase()}/api/files/${encoded}${download ? '?download=1' : ''}`
  },
}

export function formatBytes(bytes) {
  if (bytes == null || isNaN(bytes)) return ''
  if (bytes === 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB', 'TB']
  const i = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)))
  return `${(bytes / Math.pow(1024, i)).toFixed(i === 0 ? 0 : 1)} ${units[i]}`
}

export function formatDuration(seconds) {
  if (seconds == null || isNaN(seconds)) return ''
  const s = Math.floor(seconds)
  const hrs = Math.floor(s / 3600)
  const mins = Math.floor((s % 3600) / 60)
  const secs = s % 60
  if (hrs > 0) return `${hrs}:${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`
  return `${mins}:${String(secs).padStart(2, '0')}`
}

export function formatSpeed(bps) {
  if (!bps) return ''
  return `${formatBytes(bps)}/s`
}

export function formatEta(seconds) {
  if (seconds == null || isNaN(seconds) || seconds < 0) return ''
  if (seconds < 60) return `${Math.ceil(seconds)}s`
  const m = Math.floor(seconds / 60)
  const s = Math.floor(seconds % 60)
  return `${m}m ${s}s`
}
