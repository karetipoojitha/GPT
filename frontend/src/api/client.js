// Single place for all HTTP calls to the backend.
// The frontend never holds API keys - it only talks to our FastAPI server.

const BASE_URL = import.meta.env.VITE_API_BASE_URL ?? '/api'

// Fired when the backend says "Please log in" (401). AuthGate listens for it.
export const LOGGED_OUT_EVENT = 'moodgpt:logged-out'

// FastAPI returns `detail` as a string for our own errors, and as a list of
// {msg} objects for validation (422) errors. Turn both into one readable line.
function readDetail(detail) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d) => d.msg?.replace(/^Value error, /, '')).join('; ')
  return null
}

async function request(path, options = {}) {
  let response
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      credentials: 'include', // send the login cookie (also if the API is on another origin)
      headers: { 'Content-Type': 'application/json' },
      ...options,
    })
  } catch {
    throw new Error('Cannot reach the backend. Is it running on port 8000?')
  }
  if (response.status === 401 && !path.startsWith('/auth/')) {
    // The login expired or was ended elsewhere: tell the app to show the login screen.
    window.dispatchEvent(new Event(LOGGED_OUT_EVENT))
  }
  if (!response.ok) await throwResponseError(response)
  // 204 No Content (e.g. delete) has no body to parse.
  return response.status === 204 ? null : response.json()
}

function httpError(message, status) {
  const error = new Error(message)
  error.status = status // lets callers react to 404 etc.
  return error
}

async function throwResponseError(response) {
  let message = `Request failed (${response.status})`
  try {
    message = readDetail((await response.json())?.detail) ?? message
  } catch {
    /* response had no JSON body */
  }
  throw httpError(message, response.status)
}

/**
 * Send a message and read the reply as it streams in (Server-Sent Events).
 *
 * The browser's EventSource only supports GET, so this uses fetch and reads the
 * body piece by piece with a stream reader. The backend sends blocks like
 *
 *     event: token
 *     data: {"text": "Hel"}
 *     (blank line)
 *
 * onMood(analysis) is called once, onStatus(text) while links are read ("Reading the link…"),
 * onToken(text) for every piece of the reply.
 * Resolves with the `done` data ({ session, user_message, assistant_message }).
 */
// files: attached files as returned by readFile (their text is sent along with the message).
function streamMessage(id, message, files, handlers) {
  return readStream(`/sessions/${seg(id)}/messages/stream`, { message, files }, handlers)
}

// Send a voice recording (a Blob) to be turned into text; resolves with { text, language, duration }.
async function transcribe(blob) {
  let response
  try {
    response = await fetch(`${BASE_URL}/voice/transcribe`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': blob.type || 'audio/webm' },
      body: blob,
    })
  } catch {
    throw new Error('Cannot reach the backend. Is it running on port 8000?')
  }
  if (response.status === 401) window.dispatchEvent(new Event(LOGGED_OUT_EVENT))
  if (!response.ok) await throwResponseError(response)
  return response.json()
}

// Send a file's raw bytes to be read; resolves with { name, kind, title, text, truncated, note, ok }.
// It's not a form upload, so the backend needs no extra package to receive it.
async function readFile(file) {
  let response
  try {
    response = await fetch(`${BASE_URL}/files/read?filename=${encodeURIComponent(file.name)}`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/octet-stream' },
      body: file,
    })
  } catch {
    throw new Error('Cannot reach the backend. Is it running on port 8000?')
  }
  if (response.status === 401) window.dispatchEvent(new Event(LOGGED_OUT_EVENT))
  if (!response.ok) await throwResponseError(response)
  return response.json()
}

/**
 * Redo the chat's latest exchange, streamed like streamMessage. replyId is the
 * latest reply. message null = regenerate it; a text = edit the question and resend.
 */
function redoMessage(id, replyId, message, handlers) {
  const body = message == null ? {} : { message }
  return readStream(`/sessions/${seg(id)}/messages/${seg(replyId)}/redo/stream`, body, handlers)
}

async function readStream(path, body, { onMood, onStatus, onToken } = {}) {
  let response
  try {
    response = await fetch(`${BASE_URL}${path}`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    })
  } catch {
    throw new Error('Cannot reach the backend. Is it running on port 8000?')
  }
  if (response.status === 401) window.dispatchEvent(new Event(LOGGED_OUT_EVENT))
  // Errors found before streaming starts (wrong chat, bad input...) are normal HTTP errors.
  if (!response.ok) await throwResponseError(response)

  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  for (;;) {
    let chunk
    try {
      chunk = await reader.read()
    } catch {
      throw new Error('The connection was lost while the reply was being written. Please try again.')
    }
    if (chunk.done) break
    buffer += chunk.value.replaceAll('\r\n', '\n') // the format allows either line ending
    // A network chunk can end in the middle of an event: only handle complete
    // blocks (ending in a blank line) and keep the rest for the next chunk.
    const blocks = buffer.split('\n\n')
    buffer = blocks.pop()
    for (const block of blocks) {
      const { event, data } = parseEvent(block)
      if (event === 'mood') onMood?.(data)
      else if (event === 'status') onStatus?.(data.text)
      else if (event === 'token') onToken?.(data.text)
      else if (event === 'done') return data
      else if (event === 'error') throw httpError(data.detail, data.status)
    }
  }
  throw new Error('The reply ended unexpectedly. Please try again.')
}

function parseEvent(block) {
  let event = 'message'
  const data = []
  for (const line of block.split('\n')) {
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) data.push(line.slice(5).trimStart())
  }
  return { event, data: data.length ? JSON.parse(data.join('\n')) : null }
}

const json = (method, body) => ({ method, body: JSON.stringify(body) })
// Ids go into URL paths encoded, so an odd id can never point at another endpoint.
const seg = encodeURIComponent

export const api = {
  health: () => request('/health'),

  // Login (the login cookie is HttpOnly: the browser sends it, JavaScript never sees it)
  authStatus: () => request('/auth/status'),
  setup: (username, password) => request('/auth/setup', json('POST', { username, password })),
  login: (username, password) => request('/auth/login', json('POST', { username, password })),
  logout: () => request('/auth/logout', { method: 'POST' }),
  changePassword: (currentPassword, newPassword) =>
    request('/auth/password', json('PUT', { current_password: currentPassword, new_password: newPassword })),

  // Accounts (admin only)
  listUsers: () => request('/users'),
  createUser: (username, password, isAdmin) =>
    request('/users', json('POST', { username, password, is_admin: isAdmin })),
  resetPassword: (id, newPassword) => request(`/users/${seg(id)}/password`, json('PUT', { new_password: newPassword })),
  deleteUser: (id) => request(`/users/${seg(id)}`, { method: 'DELETE' }),
  analyze: (text) => request('/analyze', json('POST', { text })),

  // Chat sessions (Phase 4 backend)
  listSessions: () => request('/sessions'),
  createSession: (title) => request('/sessions', json('POST', title ? { title } : {})),
  getSession: (id) => request(`/sessions/${seg(id)}`),
  renameSession: (id, title) => request(`/sessions/${seg(id)}`, json('PATCH', { title })),
  deleteSession: (id) => request(`/sessions/${seg(id)}`, { method: 'DELETE' }),
  sendMessage: (id, message) => request(`/sessions/${seg(id)}/messages`, json('POST', { message })),
  streamMessage,
  redoMessage,
  readFile,
  transcribe,

  // Mood analytics dashboard (Phase 6). days = 0 means all time.
  dashboard: ({ days, sessionId }) => {
    const params = new URLSearchParams({ days, tz_offset: new Date().getTimezoneOffset() })
    if (sessionId) params.set('session_id', sessionId)
    return request(`/dashboard?${params}`)
  },

  // Mood insights: the weekly reflection (GET never calls the AI; POST writes today's).
  insights: () => request(`/insights/week?tz_offset=${new Date().getTimezoneOffset()}`),
  writeInsights: () => request(`/insights/week?tz_offset=${new Date().getTimezoneOffset()}`, { method: 'POST' }),

  // LLM monitoring & feedback (Phase 7)
  setFeedback: (messageId, rating, comment) =>
    request(`/messages/${seg(messageId)}/feedback`, json('PUT', { rating, comment })),
  clearFeedback: (messageId) => request(`/messages/${seg(messageId)}/feedback`, { method: 'DELETE' }),
  monitoring: ({ days }) => {
    const params = new URLSearchParams({ days, tz_offset: new Date().getTimezoneOffset() })
    return request(`/monitoring?${params}`)
  },
  runEvaluation: () => request('/monitoring/evaluate', { method: 'POST' }),

  // Important messages: star any message (yours or MoodGPT's), then find them all on one page.
  setImportant: (messageId, important) => request(`/messages/${seg(messageId)}/important`, json('PUT', { important })),
  listImportant: () => request('/important'),

  // Daily mood check-in. time is "21:00" (local time) or null for off.
  checkinSettings: () => request('/checkin/settings'),
  saveCheckinSettings: (settings) => request('/checkin/settings', json('PUT', settings)), // { time?, follow_ups? }
  // Creates today's check-in chat if it's due; returns { session } (session is null otherwise).
  checkinToday: () => request(`/checkin/today?tz_offset=${new Date().getTimezoneOffset()}`, { method: 'POST' }),
}
