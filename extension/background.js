const api = typeof browser !== 'undefined' ? browser : chrome

const MEDIA_URL_PATTERN = /\.(m3u8|mpd|mp4|webm|mov|m4v|mp3|m4a|opus|flac)(\?|$)/i
const CHUNK_NOISE_PATTERN = /(\.(ts|m4s|m4f|vtt|key)(\?|$)|seg-\d+|chunk[_-]?\d+|fragment[_-]?\d+|init\.mp4)/i
// YouTube serves adaptive video-only and audio-only streams on googlevideo.com;
// downloading those directly yields video without audio. Use "save current page" instead.
const YOUTUBE_SPLIT_HOST_PATTERN = /^https?:\/\/([^/]+\.)?googlevideo\.com\//i

const tabStreams = new Map()
const pendingHeaders = new Map()

function classifyFromUrl(url) {
  const lower = url.toLowerCase().split('?')[0]
  if (lower.endsWith('.m3u8') || url.toLowerCase().includes('m3u8')) return 'HLS'
  if (lower.endsWith('.mpd') || url.toLowerCase().includes('.mpd')) return 'DASH'
  if (/\.(mp3|m4a|opus|flac)$/.test(lower)) return 'AUDIO'
  return 'VIDEO'
}

function classifyFromContentType(ct) {
  const lower = (ct || '').toLowerCase()
  if (lower.includes('mpegurl') || lower.includes('vnd.apple.mpegurl')) return 'HLS'
  if (lower.includes('dash+xml')) return 'DASH'
  if (lower.startsWith('video/')) return 'VIDEO'
  if (lower.startsWith('audio/')) return 'AUDIO'
  return null
}

function recordStream(tabId, url, type, meta = {}) {
  if (tabId < 0 || !url) return
  if (YOUTUBE_SPLIT_HOST_PATTERN.test(url)) return
  if (CHUNK_NOISE_PATTERN.test(url) && type !== 'HLS' && type !== 'DASH') return

  const list = tabStreams.get(tabId) || []
  const existing = list.find((item) => item.url === url)
  if (existing) {
    if (!existing.referer && meta.referer) existing.referer = meta.referer
    if (!existing.origin && meta.origin) existing.origin = meta.origin
    return
  }

  // Prioritize HLS/DASH master manifests at top
  const entry = {
    url,
    type,
    referer: meta.referer || '',
    origin: meta.origin || '',
    userAgent: meta.userAgent || '',
    detectedAt: Date.now(),
  }

  if (type === 'HLS' || type === 'DASH') {
    list.unshift(entry)
  } else {
    list.push(entry)
  }

  const trimmed = list.slice(0, 30)
  tabStreams.set(tabId, trimmed)
  try {
    api.action.setBadgeText({ tabId, text: String(trimmed.length) })
    api.action.setBadgeBackgroundColor({ tabId, color: '#ffffff' })
  } catch {
    // ignore
  }
}

// 1. Capture outgoing request headers (Referer / Origin / User-Agent) & URL-matched streams
function onBeforeSendHeadersHandler(details) {
  if (details.tabId < 0) return
  let referer = ''
  let origin = ''
  let userAgent = ''
  for (const h of details.requestHeaders || []) {
    const name = h.name.toLowerCase()
    if (name === 'referer') referer = h.value || ''
    else if (name === 'origin') origin = h.value || ''
    else if (name === 'user-agent') userAgent = h.value || ''
  }

  pendingHeaders.set(details.requestId, { referer, origin, userAgent, t: Date.now() })
  if (pendingHeaders.size > 400) {
    const cutoff = Date.now() - 30000
    for (const [k, v] of pendingHeaders) {
      if (v.t < cutoff) pendingHeaders.delete(k)
    }
  }

  if (MEDIA_URL_PATTERN.test(details.url)) {
    recordStream(details.tabId, details.url, classifyFromUrl(details.url), { referer, origin, userAgent })
  }
}

try {
  // Chrome/Edge MV3 require 'extraHeaders' to read Referer and Origin headers
  api.webRequest.onBeforeSendHeaders.addListener(
    onBeforeSendHeadersHandler,
    { urls: ['<all_urls>'] },
    ['requestHeaders', 'extraHeaders']
  )
} catch {
  // Firefox does not accept 'extraHeaders'
  api.webRequest.onBeforeSendHeaders.addListener(
    onBeforeSendHeadersHandler,
    { urls: ['<all_urls>'] },
    ['requestHeaders']
  )
}

// 2. Sniff extensionless HLS / DASH / MP4 / WebM streams via response Content-Type header
api.webRequest.onHeadersReceived.addListener(
  (details) => {
    if (details.tabId < 0) return
    const meta = pendingHeaders.get(details.requestId) || {}
    pendingHeaders.delete(details.requestId)

    if (details.statusCode < 200 || details.statusCode >= 400) return

    let contentType = ''
    let contentLength = 0
    for (const h of details.responseHeaders || []) {
      const name = h.name.toLowerCase()
      if (name === 'content-type') contentType = h.value || ''
      else if (name === 'content-length') contentLength = parseInt(h.value || '0', 10) || 0
    }

    const detectedType = classifyFromContentType(contentType)
    if (!detectedType) return

    // Skip tiny video/audio snippets (< 150 KB) unless HLS/DASH manifest
    if ((detectedType === 'VIDEO' || detectedType === 'AUDIO') && contentLength > 0 && contentLength < 150000) {
      return
    }

    recordStream(details.tabId, details.url, detectedType, meta)
  },
  { urls: ['<all_urls>'] },
  ['responseHeaders']
)

api.tabs.onRemoved.addListener((tabId) => {
  tabStreams.delete(tabId)
})

api.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status === 'loading') {
    tabStreams.delete(tabId)
    try {
      api.action.setBadgeText({ tabId, text: '' })
    } catch {
      // ignore
    }
  }
})

api.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === 'GET_STREAMS') {
    sendResponse({ streams: tabStreams.get(msg.tabId) || [] })
  }
  return true
})
