import React, { useEffect, useState } from 'react'
import { FolderOpen, RefreshCw, Search, Play, Download, Trash2, Copy, Film, Music, Image as ImageIcon, File, X } from 'lucide-react'
import { api, formatBytes } from '../api'

export default function LibraryPanel({ files, downloadDir, loading, onRefresh, onNotify }) {
  const [search, setSearch] = useState('')
  const [kindFilter, setKindFilter] = useState('all')
  const [previewFile, setPreviewFile] = useState(null)

  useEffect(() => {
    if (!previewFile) return
    const onKey = (e) => {
      if (e.key === 'Escape') setPreviewFile(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [previewFile])

  const filtered = files.filter((f) => {
    if (kindFilter !== 'all' && f.kind !== kindFilter) return false
    if (search.trim() && !f.name.toLowerCase().includes(search.trim().toLowerCase())) return false
    return true
  })

  const shortDir = downloadDir ? downloadDir.replace(/^\/home\/[^/]+/, '~') : ''

  const handleCopyPath = async (fullPath) => {
    try {
      await navigator.clipboard.writeText(fullPath)
      onNotify('copied file path')
    } catch {
      onNotify(fullPath)
    }
  }

  const handleDelete = async (file) => {
    if (!window.confirm(`Delete "${file.name}" from your computer?`)) return
    try {
      await api.deleteLibraryFile(file.relative_path)
      onNotify('file deleted')
      if (previewFile?.relative_path === file.relative_path) setPreviewFile(null)
      onRefresh()
    } catch (err) {
      onNotify(err.message, 'error')
    }
  }

  const iconFor = (kind) => {
    if (kind === 'video') return <Film className="w-4 h-4 text-zinc-300" />
    if (kind === 'audio') return <Music className="w-4 h-4 text-zinc-300" />
    if (kind === 'image') return <ImageIcon className="w-4 h-4 text-zinc-300" />
    return <File className="w-4 h-4 text-zinc-500" />
  }

  return (
    <div className="w-full max-w-3xl mx-auto px-4 sm:px-8 py-10 space-y-6 animate-in">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-[-0.02em] text-white">files</h2>
          <p className="text-xs text-zinc-500 font-mono mt-1">{shortDir}</p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => api.openFolder().then((r) => onNotify(r.opened ? 'opened folder' : r.path))}
            className="px-3.5 py-2 rounded-xl bg-white hover:bg-zinc-200 text-black text-xs font-medium flex items-center gap-1.5 transition cursor-pointer"
          >
            <FolderOpen className="w-3.5 h-3.5" /> open folder
          </button>
          <button
            type="button"
            onClick={onRefresh}
            className="p-2 rounded-xl surface hover:border-zinc-700 text-zinc-400 hover:text-white transition cursor-pointer"
            title="refresh"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
          </button>
        </div>
      </div>

      {/* Search & Filter */}
      <div className="flex flex-wrap items-center gap-2.5">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-3.5 h-3.5 text-zinc-600 absolute left-3.5 top-1/2 -translate-y-1/2" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="filter files..."
            className="w-full rounded-xl bg-[#0d0d0f] border border-zinc-900 focus:border-zinc-600 pl-9 pr-3 py-2 text-xs text-white placeholder-zinc-600 focus:outline-none transition"
          />
        </div>
        <div className="inline-flex rounded-xl bg-[#0d0d0f] border border-zinc-900 p-1">
          {['all', 'video', 'audio', 'image'].map((k) => (
            <button
              key={k}
              type="button"
              onClick={() => setKindFilter(k)}
              className={`px-3 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                kindFilter === k ? 'bg-white text-black' : 'text-zinc-500 hover:text-zinc-200'
              }`}
            >
              {k}
            </button>
          ))}
        </div>
      </div>

      {/* File List */}
      {filtered.length === 0 ? (
        <div className="py-20 text-center text-xs text-zinc-600">
          {files.length === 0 ? 'no saved files yet' : 'no matching files'}
        </div>
      ) : (
        <div className="rounded-2xl surface divide-y divide-zinc-900 overflow-hidden">
          {filtered.map((file) => (
            <div
              key={file.relative_path}
              className="flex items-center justify-between gap-3 px-4 py-3 hover:bg-zinc-950/70 transition group"
            >
              <div className="flex items-center gap-3 min-w-0 flex-1">
                <div className="w-9 h-9 rounded-xl bg-zinc-900 flex items-center justify-center shrink-0">
                  {iconFor(file.kind)}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="text-[13px] font-medium text-white truncate" title={file.name}>
                    {file.name}
                  </div>
                  <div className="text-[11px] text-zinc-500 mt-0.5 tabular-nums flex items-center gap-2">
                    <span className="uppercase font-mono">{file.ext || 'file'}</span>
                    <span>· {formatBytes(file.size)}</span>
                    <span className="hidden sm:inline">· {new Date(file.modified_at * 1000).toLocaleDateString()}</span>
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-1 shrink-0">
                {['video', 'audio', 'image'].includes(file.kind) && (
                  <button
                    type="button"
                    onClick={() => setPreviewFile(file)}
                    title="play"
                    className="p-2 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-900 transition cursor-pointer"
                  >
                    <Play className="w-3.5 h-3.5" />
                  </button>
                )}
                <a
                  href={api.fileUrl(file.relative_path, true)}
                  title="download copy"
                  className="p-2 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-900 transition"
                >
                  <Download className="w-3.5 h-3.5" />
                </a>
                <button
                  type="button"
                  onClick={() => handleCopyPath(file.full_path)}
                  title="copy path"
                  className="p-2 rounded-lg text-zinc-400 hover:text-white hover:bg-zinc-900 transition cursor-pointer"
                >
                  <Copy className="w-3.5 h-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => handleDelete(file)}
                  title="delete"
                  className="p-2 rounded-lg text-zinc-600 hover:text-red-400 hover:bg-zinc-900 transition cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Cinema Preview Modal */}
      {previewFile && (
        <div
          className="fixed inset-0 z-50 bg-black/90 backdrop-blur-md flex items-center justify-center p-4 animate-in"
          onClick={() => setPreviewFile(null)}
        >
          <div
            className="w-full max-w-4xl rounded-2xl bg-[#0a0a0c] border border-zinc-800 overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-4 py-3 border-b border-zinc-900">
              <span className="text-xs font-medium text-zinc-300 truncate pr-4">{previewFile.name}</span>
              <button
                type="button"
                onClick={() => setPreviewFile(null)}
                className="p-1.5 rounded-lg text-zinc-500 hover:text-white hover:bg-zinc-900 cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="bg-black flex items-center justify-center p-3">
              {previewFile.kind === 'video' && (
                <video src={api.fileUrl(previewFile.relative_path)} controls autoPlay className="max-h-[75vh] w-full rounded-lg" />
              )}
              {previewFile.kind === 'audio' && (
                <div className="py-12 px-6 w-full max-w-lg">
                  <audio src={api.fileUrl(previewFile.relative_path)} controls autoPlay className="w-full" />
                </div>
              )}
              {previewFile.kind === 'image' && (
                <img src={api.fileUrl(previewFile.relative_path)} alt="" className="max-h-[75vh] object-contain rounded-lg" />
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
