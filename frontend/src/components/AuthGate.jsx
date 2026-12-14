import { useCallback, useEffect, useState } from 'react'
import { api, LOGGED_OUT_EVENT } from '../api/client'
import Login from '../pages/Login'
import { BrandMark } from './Icons'

// Decides what to show: first-time setup, the login screen, or the app.
// The app only mounts after login, so each user starts with a clean state,
// and logging out unmounts it again (nothing from the last user stays in memory).
export default function AuthGate({ children }) {
  const [status, setStatus] = useState(null) // { setup_needed, user }
  const [error, setError] = useState(null)

  const refresh = useCallback(() => {
    setError(null)
    api.authStatus().then(setStatus).catch((err) => setError(err.message))
  }, [])

  useEffect(refresh, [refresh])

  // Any request answered with "Please log in" (expired login) brings back the login screen.
  useEffect(() => {
    const onLoggedOut = () => setStatus((s) => (s ? { ...s, user: null } : s))
    window.addEventListener(LOGGED_OUT_EVENT, onLoggedOut)
    return () => window.removeEventListener(LOGGED_OUT_EVENT, onLoggedOut)
  }, [])

  const logout = useCallback(async () => {
    try {
      await api.logout()
    } catch {
      /* already logged out on the server: just show the login screen */
    }
    setStatus((s) => ({ ...s, user: null }))
  }, [])

  if (error) {
    return (
      <div className="auth-page">
        <div className="auth-card">
          <h1 className="auth-brand"><BrandMark size={36} /> MoodGPT</h1>
          <p className="banner error" role="alert">{error}</p>
          <button className="primary" onClick={refresh}>Try again</button>
        </div>
      </div>
    )
  }
  if (!status) return <p className="sub center auth-loading">Loading…</p>
  if (!status.user) {
    return (
      <Login
        setup={status.setup_needed}
        onLoggedIn={(user) => setStatus({ setup_needed: false, user })}
      />
    )
  }
  return children({ user: status.user, logout })
}
