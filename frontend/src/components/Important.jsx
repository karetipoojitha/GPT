import { useEffect, useMemo, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { api } from '../api/client'
import { moodOf } from '../mood'
import { MenuIcon, StarIcon } from './Icons'

// A full timestamp from the backend -> "Thu, 10 Dec, 14:05" in the user's own time zone.
const when = (iso) =>
  new Date(iso).toLocaleString(undefined, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })

const LONG = 500 // longer messages are folded until "Show more" is clicked
const FILTERS = [
  ['all', 'All'],
  ['user', 'My messages'],
  ['assistant', "MoodGPT's replies"],
]

const markdownComponents = { a: (props) => <a {...props} target="_blank" rel="noreferrer" /> }

function ImportantItem({ item, onOpen, onRemove }) {
  const [expanded, setExpanded] = useState(false)
  const [removing, setRemoving] = useState(false)
  const [failed, setFailed] = useState(false)
  const long = item.content.length > LONG
  const mine = item.role === 'user'

  const remove = async () => {
    setRemoving(true)
    setFailed(false)
    try {
      await api.setImportant(item.message_id, false)
      onRemove(item.message_id)
    } catch {
      setRemoving(false)
      setFailed(true)
    }
  }

  return (
    <li className="card important-item">
      <div className="important-head">
        <span className={`important-who ${mine ? 'mine' : 'bot'}`}>
          {mine ? 'You' : 'MoodGPT'}
          {mine && item.emotion && <span title={item.emotion}> {moodOf(item.emotion).emoji}</span>}
        </span>
        <span className="sub">
          in <button className="link-btn" onClick={() => onOpen(item)}>{item.session_title}</button>
          {' · '}{when(item.created_at)}
        </span>
      </div>
      <div className={`important-text${long && !expanded ? ' folded' : ''}`}>
        {mine ? (
          <p className="plain-text">{item.content}</p>
        ) : (
          <div className="markdown">
            <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>{item.content}</ReactMarkdown>
          </div>
        )}
      </div>
      <div className="important-actions">
        {long && (
          <button className="toggle" onClick={() => setExpanded((e) => !e)}>{expanded ? 'Show less' : 'Show more'}</button>
        )}
        <button className="toggle" onClick={() => onOpen(item)}>Open in chat</button>
        <button className="icon-btn star on" onClick={remove} disabled={removing}
          aria-label="Remove from important" title="Remove from important">
          <StarIcon filled />
        </button>
        {failed && <span className="sub error-text">Couldn't remove</span>}
      </div>
    </li>
  )
}

// Every message the user marked as important (⭐), from all chats, most recently marked first.
export default function Important({ onOpenMessage, onOpenSidebar }) {
  const [items, setItems] = useState(null)
  const [error, setError] = useState(null)
  const [filter, setFilter] = useState('all')
  const [query, setQuery] = useState('')

  useEffect(() => {
    api.listImportant().then(setItems).catch((err) => setError(err.message))
  }, [])

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase()
    return (items ?? []).filter(
      (i) =>
        (filter === 'all' || i.role === filter) &&
        (!q || i.content.toLowerCase().includes(q) || i.session_title.toLowerCase().includes(q)),
    )
  }, [items, filter, query])

  let body
  if (error) body = <p className="banner error" role="alert">{error}</p>
  else if (!items) body = <p className="sub">Loading…</p>
  else if (items.length === 0) {
    body = (
      <section className="card empty-important">
        <p className="empty-star" aria-hidden="true">☆</p>
        <h2 className="card-title">Nothing marked yet</h2>
        <p className="sub">
          Click the ☆ under any message in a chat (yours or MoodGPT's) to mark it as important. It will show up here.
        </p>
      </section>
    )
  } else {
    body = (
      <>
        <div className="filters">
          <div className="segmented" role="group" aria-label="Show">
            {FILTERS.map(([value, label]) => (
              <button key={value} aria-pressed={filter === value} onClick={() => setFilter(value)}>{label}</button>
            ))}
          </div>
          <input className="important-search" type="search" value={query} placeholder="Search marked messages"
            aria-label="Search marked messages" onChange={(e) => setQuery(e.target.value)} />
          <span className="sub">{shown.length} of {items.length}</span>
        </div>
        {shown.length === 0 ? (
          <p className="sub">No marked messages match.</p>
        ) : (
          <ul className="important-list">
            {shown.map((item) => (
              <ImportantItem key={item.message_id} item={item} onOpen={onOpenMessage}
                onRemove={(id) => setItems((list) => list.filter((i) => i.message_id !== id))} />
            ))}
          </ul>
        )}
      </>
    )
  }

  return (
    <main className="chat dashboard">
      <header className="chat-header">
        <button className="icon-btn mobile-only" onClick={onOpenSidebar} aria-label="Open chats">
          <MenuIcon />
        </button>
        <h1 className="chat-title">Important</h1>
      </header>
      <div className="thread">
        <div className="dash-inner important-page">{body}</div>
      </div>
    </main>
  )
}
