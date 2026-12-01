const api = typeof browser !== 'undefined' ? browser : chrome

const serverInput = document.getElementById('server-url')
const presetSelect = document.getElementById('preset')
const statusEl = document.getElementById('status')
const streamsEl = document.getElementById('streams')
const openUiLink = document.getElementById('open-ui')

function setStatus(text, isErr = false) {
  statusEl.textContent = text
  statusEl.className = isErr ? 'err' : ''
}

api.storage.local.get(['serverUrl', 'preset'], (data) => {
  if (data?.serverUrl) {
    serverInput.value = data.serverUrl
    openUiLink.href = data.serverUrl
  }
  if (data?.preset) presetSelect.value = data.preset
})

serverInput.addEventListener('change', () => {
  const val = serverInput.value.trim().replace(/\/+$/, '') || 'http://127.0.0.1:8000'
  serverInput.value = val
  openUiLink.href = val
  api.storage.local.set({ serverUrl: val })
})

presetSelect.addEventListener('change', () => {
  api.storage.local.set({ preset: presetSelect.value })
})

async function sendToDownVid(payload) {
  const base = (serverInput.value.trim() || 'http://127.0.0.1:8000').replace(/\/+$/, '')
  setStatus('sending to downvid...')
  try {
    const res = await fetch(`${base}/api/downloads`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    const data = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`)
    setStatus('queued — saving to your computer!')
  } catch (err) {
    setStatus(`error: ${err.message}. is downvid running?`, true)
  }
}

api.tabs.query({ active: true, currentWindow: true }, (tabs) => {
  const tab = tabs[0]
  if (!tab) return

  document.getElementById('send-page').addEventListener('click', () => {
    sendToDownVid({
      url: tab.url,
      title: tab.title || '',
      referer: tab.url,
      preset: presetSelect.value,
      engine: 'auto',
    })
  })

  api.runtime.sendMessage({ type: 'GET_STREAMS', tabId: tab.id }, (resp) => {
    const streams = resp?.streams || []
    if (!streams.length) return
    streamsEl.innerHTML = ''
    for (const s of streams) {
      const row = document.createElement('div')
      row.className = 'stream-item'

      const info = document.createElement('div')
      const badge = document.createElement('span')
      badge.className = 'badge'
      badge.textContent = s.type
      const urlDiv = document.createElement('div')
      urlDiv.className = 'stream-url'
      urlDiv.textContent = s.url
      urlDiv.title = s.url
      info.appendChild(badge)
      info.appendChild(urlDiv)

      const btn = document.createElement('button')
      btn.className = 'btn-small'
      btn.textContent = 'save'
      btn.addEventListener('click', () => {
        sendToDownVid({
          url: s.url,
          title: tab.title || '',
          referer: s.referer || tab.url,
          origin: s.origin || '',
          user_agent: s.userAgent || '',
          preset: presetSelect.value,
          engine: 'auto',
        })
      })

      row.appendChild(info)
      row.appendChild(btn)
      streamsEl.appendChild(row)
    }
  })
})
