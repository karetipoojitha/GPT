import { useState } from 'react'
import { BrandMark, ChartIcon, LogoutIcon, PencilIcon, PlusIcon, PulseIcon, StarIcon, TrashIcon, UsersIcon } from './Icons'

const DAY = 24 * 60 * 60 * 1000

// Group chats like ChatGPT: Today, Yesterday, Previous 7 days, Older.
function groupByDate(sessions) {
  const startOfToday = new Date().setHours(0, 0, 0, 0)
  const groups = { Today: [], Yesterday: [], 'Previous 7 days': [], Older: [] }
  for (const s of sessions) {
    const t = new Date(s.updated_at).getTime()
    if (t >= startOfToday) groups.Today.push(s)
    else if (t >= startOfToday - DAY) groups.Yesterday.push(s)
    else if (t >= startOfToday - 7 * DAY) groups['Previous 7 days'].push(s)
    else groups.Older.push(s)
  }
  return Object.entries(groups).filter(([, list]) => list.length > 0)
}

function SessionItem({ session, active, onSelect, onRename, onDelete }) {
  const [mode, setMode] = useState('view') // view | rename | confirm
  const [title, setTitle] = useState(session.title)
  const [busy, setBusy] = useState(false)

  const saveTitle = async () => {
    const clean = title.trim()
    if (!clean || clean === session.title) {
      setTitle(session.title)
      setMode('view')
      return
    }
    setBusy(true)
    try {
      await onRename(session.id, clean)
      setMode('view')
    } catch {
      setTitle(session.title)
      setMode('view')
    } finally {
      setBusy(false)
    }
  }

  if (mode === 'rename') {
    return (
      <li className="session editing">
        <input
          aria-label="Chat title"
          value={title}
          maxLength={200}
          autoFocus
          disabled={busy}
          onChange={(e) => setTitle(e.target.value)}
          onBlur={saveTitle}
          onKeyDown={(e) => {
            if (e.key === 'Enter') saveTitle()
            if (e.key === 'Escape') {
              setTitle(session.title)
              setMode('view')
            }
          }}
        />
      </li>
    )
  }

  if (mode === 'confirm') {
    return (
      <li className="session confirm">
        <span>Delete this chat?</span>
        <button className="danger" disabled={busy} onClick={async () => {
          setBusy(true)
          try {
            await onDelete(session.id)
          } catch {
            setBusy(false)
            setMode('view')
          }
        }}>Delete</button>
        <button onClick={() => setMode('view')} disabled={busy}>Cancel</button>
      </li>
    )
  }

  return (
    <li className={`session${active ? ' active' : ''}`}>
      <button className="session-title" onClick={() => onSelect(session.id)} title={session.title}>
        {session.title}
      </button>
      <span className="session-actions">
        <button aria-label={`Rename ${session.title}`} title="Rename" onClick={() => {
          setTitle(session.title) // the title may have changed since this item appeared
          setMode('rename')
        }}>
          <PencilIcon />
        </button>
        <button aria-label={`Delete ${session.title}`} title="Delete" onClick={() => setMode('confirm')}>
          <TrashIcon />
        </button>
      </span>
    </li>
  )
}

export default function Sidebar({ sessions, loading, error, activeId, open, dashboardActive, onOpenDashboard, monitoringActive, onOpenMonitoring, user, page, onOpenPage, onLogout, onNewChat, onSelect, onRename, onDelete, onClose }) {
  return (
    <>
      <aside className={`sidebar${open ? ' open' : ''}`} aria-label="Chats">
        <div className="sidebar-top">
          <span className="brand"><BrandMark size={28} /> MoodGPT</span>
          <button className="new-chat" onClick={onNewChat}>
            <PlusIcon /> New chat
          </button>
          <button
            className={`nav-link${dashboardActive ? ' active' : ''}`}
            onClick={onOpenDashboard}
            aria-current={dashboardActive ? 'page' : undefined}
          >
            <ChartIcon /> Mood dashboard
          </button>
          <button
            className={`nav-link${page === 'important' ? ' active' : ''}`}
            onClick={() => onOpenPage('important')}
            aria-current={page === 'important' ? 'page' : undefined}
          >
            <StarIcon /> Important
          </button>
          {user.is_admin && (
            <button
              className={`nav-link${monitoringActive ? ' active' : ''}`}
              onClick={onOpenMonitoring}
              aria-current={monitoringActive ? 'page' : undefined}
            >
              <PulseIcon /> LLM monitoring
            </button>
          )}
        </div>
        <nav className="session-list">
          {loading && <p className="sidebar-note">Loading chats…</p>}
          {error && <p className="sidebar-note error">{error}</p>}
          {!loading && !error && sessions.length === 0 && (
            <p className="sidebar-note">No chats yet. Your conversations will appear here.</p>
          )}
          {groupByDate(sessions).map(([label, list]) => (
            <section key={label}>
              <h2>{label}</h2>
              <ul>
                {list.map((s) => (
                  <SessionItem
                    key={s.id}
                    session={s}
                    active={s.id === activeId}
                    onSelect={onSelect}
                    onRename={onRename}
                    onDelete={onDelete}
                  />
                ))}
              </ul>
            </section>
          ))}
        </nav>
        <div className="sidebar-footer">
          {user.is_admin && (
            <button className={`nav-link${page === 'users' ? ' active' : ''}`} onClick={() => onOpenPage('users')}
              aria-current={page === 'users' ? 'page' : undefined}>
              <UsersIcon /> Users
            </button>
          )}
          <div className="account-row">
            <button className={`nav-link${page === 'account' ? ' active' : ''}`} onClick={() => onOpenPage('account')}
              aria-current={page === 'account' ? 'page' : undefined} title="Account and password">
              <span className="user-avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
              <span className="account-name">{user.username}</span>
              {user.is_admin && <span className="role-badge">Admin</span>}
            </button>
            <button className="logout" onClick={onLogout} aria-label="Log out" title="Log out">
              <LogoutIcon />
            </button>
          </div>
        </div>
      </aside>
      {open && <div className="scrim" onClick={onClose} aria-hidden="true" />}
    </>
  )
}
