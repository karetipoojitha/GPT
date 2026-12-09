import { useState } from 'react'
import { api } from '../api/client'
import { MenuIcon } from './Icons'

// Your account: who you are, change your password, log out.
export default function Account({ user, onLogout, onOpenSidebar }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [confirm, setConfirm] = useState('')
  const [message, setMessage] = useState(null) // { ok: bool, text }
  const [busy, setBusy] = useState(false)

  const submit = async (e) => {
    e.preventDefault()
    if (next !== confirm) {
      setMessage({ ok: false, text: "The new passwords don't match." })
      return
    }
    setBusy(true)
    setMessage(null)
    try {
      await api.changePassword(current, next)
      setCurrent('')
      setNext('')
      setConfirm('')
      setMessage({ ok: true, text: 'Password changed. Other browsers where you were logged in have been logged out.' })
    } catch (err) {
      setMessage({ ok: false, text: err.message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="chat dashboard">
      <header className="chat-header">
        <button className="icon-btn mobile-only" onClick={onOpenSidebar} aria-label="Open chats">
          <MenuIcon />
        </button>
        <h1 className="chat-title">Account</h1>
      </header>
      <div className="thread">
        <div className="dash-inner narrow">
          <section className="card">
            <h2 className="card-title">{user.username}</h2>
            <p className="sub">
              {user.is_admin ? 'Admin: can manage users and see LLM monitoring.' : 'Regular user.'}{' '}
              Member since {new Date(user.created_at).toLocaleDateString()}.
            </p>
            <div>
              <button className="toggle" onClick={onLogout}>Log out</button>
            </div>
          </section>

          <form className="card form" onSubmit={submit}>
            <h2 className="card-title">Change password</h2>
            <label>
              Current password
              <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)}
                autoComplete="current-password" required maxLength={128} />
            </label>
            <label>
              <span>New password <span className="hint">(at least 8 characters)</span></span>
              <input type="password" value={next} onChange={(e) => setNext(e.target.value)}
                autoComplete="new-password" required minLength={8} maxLength={128} />
            </label>
            <label>
              Repeat new password
              <input type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
                autoComplete="new-password" required maxLength={128} />
            </label>
            {message && (
              <p className={message.ok ? 'form-ok' : 'auth-error'} role={message.ok ? 'status' : 'alert'}>
                {message.text}
              </p>
            )}
            <div>
              <button className="primary" type="submit" disabled={busy}>
                {busy ? 'Saving…' : 'Change password'}
              </button>
            </div>
          </form>
        </div>
      </div>
    </main>
  )
}
