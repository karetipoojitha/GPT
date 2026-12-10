import { useEffect, useState } from 'react'
import { api } from '../api/client'
import { MenuIcon } from './Icons'

// Daily mood check-in: on/off and the time (your local time).
function DailyCheckin() {
  const [saved, setSaved] = useState(undefined) // undefined = loading, null = off, "21:00" = on
  const [on, setOn] = useState(false)
  const [time, setTime] = useState('21:00')
  const [followUps, setFollowUps] = useState(true)
  const [savedFollowUps, setSavedFollowUps] = useState(true)
  const [message, setMessage] = useState(null) // { ok: bool, text }
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    api
      .checkinSettings()
      .then(({ time: t, follow_ups: f }) => {
        setSaved(t)
        setOn(t !== null)
        if (t) setTime(t)
        setFollowUps(f)
        setSavedFollowUps(f)
      })
      .catch((err) => setMessage({ ok: false, text: err.message }))
  }, [])

  const save = async (e) => {
    e.preventDefault()
    setBusy(true)
    setMessage(null)
    try {
      const { time: t, follow_ups: f } = await api.saveCheckinSettings({ time: on ? time : null, follow_ups: followUps })
      setSaved(t)
      setSavedFollowUps(f)
      setMessage({
        ok: true,
        text: [
          t ? `Saved. Each day after ${t}, a check-in chat will be waiting for you in MoodGPT.` : 'Daily check-ins are off.',
          f ? 'After a hard day, MoodGPT will check in the next morning.' : 'Follow-ups after a hard day are off.',
        ].join(' '),
      })
    } catch (err) {
      setMessage({ ok: false, text: err.message })
    } finally {
      setBusy(false)
    }
  }

  const changed = saved !== undefined && ((on ? time : null) !== saved || followUps !== savedFollowUps)
  return (
    <form className="card form" onSubmit={save}>
      <h2 className="card-title">Daily mood check-in</h2>
      <p className="sub">
        Once a day, MoodGPT starts a chat asking how your day was. Your answer adds a point to your mood
        dashboard, even on days you wouldn&apos;t have chatted. It appears the first time you open MoodGPT
        after the time you choose.
      </p>
      <label className="check">
        <input type="checkbox" checked={on} onChange={(e) => setOn(e.target.checked)} disabled={saved === undefined} />
        Check in with me every day
      </label>
      {on && (
        <label>
          Time <span className="hint">(your local time)</span>
          <input type="time" value={time} onChange={(e) => setTime(e.target.value)} required />
        </label>
      )}
      <label className="check">
        <input type="checkbox" checked={followUps} onChange={(e) => setFollowUps(e.target.checked)} disabled={saved === undefined} />
        Check on me after a hard day
      </label>
      <p className="sub">
        If yesterday&apos;s messages were mostly negative, MoodGPT opens a short, gentle follow-up the next
        time you open it (from 6 am). It never starts more than one chat a day.
      </p>
      {message && (
        <p className={message.ok ? 'form-ok' : 'auth-error'} role={message.ok ? 'status' : 'alert'}>
          {message.text}
        </p>
      )}
      <div>
        <button className="primary" type="submit" disabled={busy || !changed}>
          {busy ? 'Saving…' : 'Save'}
        </button>
      </div>
    </form>
  )
}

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

          <DailyCheckin />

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
