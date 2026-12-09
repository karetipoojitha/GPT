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
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      message = readDetail((await response.json())?.detail) ?? message
    } catch {
      /* response had no JSON body */
    }
    const error = new Error(message)
    error.status = response.status // lets callers react to 404 etc.
    throw error
  }
  // 204 No Content (e.g. delete) has no body to parse.
  return response.status === 204 ? null : response.json()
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

  // Mood analytics dashboard (Phase 6). days = 0 means all time.
  dashboard: ({ days, sessionId }) => {
    const params = new URLSearchParams({ days, tz_offset: new Date().getTimezoneOffset() })
    if (sessionId) params.set('session_id', sessionId)
    return request(`/dashboard?${params}`)
  },

  // LLM monitoring & feedback (Phase 7)
  setFeedback: (messageId, rating, comment) =>
    request(`/messages/${seg(messageId)}/feedback`, json('PUT', { rating, comment })),
  clearFeedback: (messageId) => request(`/messages/${seg(messageId)}/feedback`, { method: 'DELETE' }),
  monitoring: ({ days }) => {
    const params = new URLSearchParams({ days, tz_offset: new Date().getTimezoneOffset() })
    return request(`/monitoring?${params}`)
  },
  runEvaluation: () => request('/monitoring/evaluate', { method: 'POST' }),
}
