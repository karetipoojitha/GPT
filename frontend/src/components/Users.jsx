import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'
import { MenuIcon } from './Icons'

const when = (iso) => (iso ? new Date(iso).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : 'Never')

function UserRow({ account, isMe, onChanged }) {
  const [mode, setMode] = useState('view') // view | reset | confirm
  const [password, setPassword] = useState('')
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  const run = async (action) => {
    setBusy(true)
    setError(null)
    try {
      await action()
      setMode('view')
      setPassword('')
      onChanged()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <tr>
      <td>
        {account.username} {isMe && <span className="sub">(you)</span>}
      </td>
      <td>{account.is_admin ? 'Admin' : 'User'}</td>
      <td className="num">{account.chats}</td>
      <td>{when(account.last_login_at)}</td>
      <td className="row-actions">
        {mode === 'view' && (
          <>
            <button className="toggle" onClick={() => setMode('reset')}>Set password</button>
            {!isMe && <button className="toggle danger-text" onClick={() => setMode('confirm')}>Delete</button>}
          </>
        )}
        {mode === 'reset' && (
          <form className="inline-form" onSubmit={(e) => { e.preventDefault(); run(() => api.resetPassword(account.id, password)) }}>
            <input type="password" placeholder="New password (8+ characters)" value={password} autoFocus
              onChange={(e) => setPassword(e.target.value)} minLength={8} maxLength={128} required
              aria-label={`New password for ${account.username}`} autoComplete="new-password" />
            <button className="primary" disabled={busy}>Save</button>
            <button type="button" className="toggle" onClick={() => setMode('view')}>Cancel</button>
          </form>
        )}
        {mode === 'confirm' && (
          <span className="inline-form">
            <span>Delete {account.username} and their {account.chats} chats?</span>
            <button className="primary danger" disabled={busy} onClick={() => run(() => api.deleteUser(account.id))}>Delete</button>
            <button className="toggle" onClick={() => setMode('view')}>Cancel</button>
          </span>
        )}
        {error && <span className="auth-error">{error}</span>}
      </td>
    </tr>
  )
}

// Admin page: every account, create new ones, set passwords, delete.
export default function Users({ user, onOpenSidebar }) {
  const [users, setUsers] = useState(null)
  const [loadError, setLoadError] = useState(null)
  const [form, setForm] = useState({ username: '', password: '', isAdmin: false })
  const [message, setMessage] = useState(null)
  const [busy, setBusy] = useState(false)

  const load = useCallback(() => {
    api.listUsers().then(setUsers).catch((err) => setLoadError(err.message))
  }, [])
  useEffect(load, [load])

  const create = async (e) => {
    e.preventDefault()
    setBusy(true)
    setMessage(null)
    try {
      const created = await api.createUser(form.username, form.password, form.isAdmin)
      setMessage({ ok: true, text: `Account "${created.username}" created. Share the password with them; they can change it under Account.` })
      setForm({ username: '', password: '', isAdmin: false })
      load()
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
        <h1 className="chat-title">Users</h1>
      </header>
      <div className="thread">
        <div className="dash-inner">
          <form className="card form" onSubmit={create}>
            <h2 className="card-title">Add a user</h2>
            <div className="form-row">
              <label>
                Username
                <input value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })}
                  required maxLength={32} autoComplete="off" />
              </label>
              <label>
                <span>Password <span className="hint">(8+ characters)</span></span>
                <input type="password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })}
                  required minLength={8} maxLength={128} autoComplete="new-password" />
              </label>
              <label className="check">
                <input type="checkbox" checked={form.isAdmin} onChange={(e) => setForm({ ...form, isAdmin: e.target.checked })} />
                Admin
              </label>
              <button className="primary" type="submit" disabled={busy}>{busy ? 'Adding…' : 'Add user'}</button>
            </div>
            {message && (
              <p className={message.ok ? 'form-ok' : 'auth-error'} role={message.ok ? 'status' : 'alert'}>{message.text}</p>
            )}
          </form>

          <section className="card">
            <h2 className="card-title">Accounts</h2>
            {loadError && <p className="banner error" role="alert">{loadError}</p>}
            {!users && !loadError && <p className="sub">Loading…</p>}
            {users && (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Username</th><th>Role</th><th className="num">Chats</th><th>Last login</th><th>Actions</th></tr>
                  </thead>
                  <tbody>
                    {users.map((u) => (
                      <UserRow key={u.id} account={u} isMe={u.id === user.id} onChanged={load} />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      </div>
    </main>
  )
}
