import { useState } from 'react'
import { api } from '../api/client'
import { BrandMark } from '../components/Icons'

// The login screen. On the very first start (no accounts yet) it creates the admin account.
export default function Login({ setup, onLoggedIn }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [confirm, setConfirm] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    setError(null)
    if (setup && password !== confirm) {
      setError("The two passwords don't match.")
      return
    }
    setBusy(true)
    try {
      const user = setup ? await api.setup(username, password) : await api.login(username, password)
      onLoggedIn(user)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <div className="auth-page">
      <form className="auth-card" onSubmit={submit}>
        <h1 className="auth-brand"><BrandMark size={36} /> MoodGPT</h1>
        {setup ? (
          <p className="sub">
            Welcome! Create the <strong>admin account</strong>. The admin can add other users and see LLM
            monitoring. Chats you already have will belong to this account.
          </p>
        ) : (
          <p className="sub">Log in to continue.</p>
        )}

        <label>
          Username
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            autoFocus
            required
            maxLength={32}
          />
        </label>
        {setup && <span className="hint">3–32 characters: letters, numbers, dots, dashes or underscores.</span>}

        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={setup ? 'new-password' : 'current-password'}
            required
            maxLength={128}
          />
        </label>
        {setup && (
          <>
            <span className="hint">At least 8 characters.</span>
            <label>
              Repeat password
              <input
                type="password"
                value={confirm}
                onChange={(e) => setConfirm(e.target.value)}
                autoComplete="new-password"
                required
                maxLength={128}
              />
            </label>
          </>
        )}

        {error && <p className="auth-error" role="alert">{error}</p>}
        <button className="primary wide" type="submit" disabled={busy}>
          {busy ? 'Please wait…' : setup ? 'Create admin account' : 'Log in'}
        </button>
        {!setup && <p className="sub small">No account? Ask your MoodGPT admin to create one for you.</p>}
      </form>
    </div>
  )
}
