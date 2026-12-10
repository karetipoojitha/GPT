import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from './api/client'
import Account from './components/Account'
import Composer from './components/Composer'
import Dashboard from './components/Dashboard'
import Monitoring from './components/Monitoring'
import EmptyState from './components/EmptyState'
import Important from './components/Important'
import { MenuIcon, PlusIcon } from './components/Icons'
import Message, { TypingIndicator } from './components/Message'
import Sidebar from './components/Sidebar'
import Users from './components/Users'
import { useChat } from './hooks/useChat'
import { useDailyCheckin } from './hooks/useDailyCheckin'
import { useSessions } from './hooks/useSessions'
import { moodOf, pct } from './mood'
import './App.css'

// How the user's mood changed across this chat: one emoji per message.
// Long chats show the latest 8.
function MoodJourney({ messages }) {
  const moods = messages.filter((m) => m.role === 'user' && m.emotion)
  if (moods.length === 0) return null
  const shown = moods.slice(-8)
  return (
    <div className="journey" aria-label={`Mood journey: ${moods.map((m) => m.emotion).join(', ')}`}>
      <span className="sub">Mood journey</span>
      {moods.length > shown.length && <span className="sub">…</span>}
      {shown.map((m, i) => (
        <span key={m.id} className="journey-step">
          {i > 0 && <span className="journey-arrow" aria-hidden="true">→</span>}
          <span title={`${m.emotion} ${pct(m.emotion_confidence)}: “${m.content.slice(0, 60)}”`}>{moodOf(m.emotion).emoji}</span>
        </span>
      ))}
    </div>
  )
}

// The open chat lives in the URL hash (#<session id>), so a refresh, a
// bookmark or the browser's Back button all bring you to the same chat.
// #dashboard and #monitoring open those pages instead (session ids are UUIDs, so no clash).
const DASHBOARD = 'dashboard'
const MONITORING = 'monitoring' // admin only
const USERS = 'users' // admin only
const ACCOUNT = 'account'
const IMPORTANT = 'important' // all starred messages
const PAGES = [DASHBOARD, MONITORING, USERS, ACCOUNT, IMPORTANT]
const readHash = () => {
  try {
    return decodeURIComponent(window.location.hash.slice(1)) || null
  } catch {
    return null // a malformed link like #% opens a new chat instead of crashing
  }
}

function App({ user, onLogout }) {
  const [activeId, setActiveIdState] = useState(readHash)
  const [sidebarOpen, setSidebarOpen] = useState(false) // only matters on small screens
  const [health, setHealth] = useState(null)
  const [healthError, setHealthError] = useState(null)

  const setActiveId = useCallback((id) => {
    if (readHash() !== id) {
      const url = id ? `#${encodeURIComponent(id)}` : window.location.pathname
      window.history.pushState(null, '', url)
    }
    setActiveIdState(id)
  }, [])

  useEffect(() => {
    const onNav = () => setActiveIdState(readHash())
    window.addEventListener('popstate', onNav)
    return () => window.removeEventListener('popstate', onNav)
  }, [])

  useEffect(() => {
    api.health().then(setHealth).catch((err) => setHealthError(err.message))
  }, [])

  // Admin pages fall back to a new chat for regular users (the backend refuses them anyway).
  const page = PAGES.includes(activeId) && (user.is_admin || ![MONITORING, USERS].includes(activeId)) ? activeId : null
  const showDashboard = page === DASHBOARD
  const showMonitoring = page === MONITORING
  const chatId = PAGES.includes(activeId) ? null : activeId

  const sessions = useSessions()
  const chat = useChat({ activeId: chatId, setActiveId, upsertSession: sessions.upsert })
  const checkin = useDailyCheckin({ upsertSession: sessions.upsert, activeId, setActiveId })
  const active = sessions.sessions.find((s) => s.id === chatId)

  const openChat = (id) => {
    setActiveId(id)
    setSidebarOpen(false)
  }

  // Opened from the Important page: show the chat, then scroll to that message and make it glow.
  const [focusId, setFocusId] = useState(null)
  const openMessage = (item) => {
    setFocusId(item.message_id)
    openChat(item.session_id)
  }

  const deleteChat = async (id) => {
    await sessions.remove(id)
    // Compare with the chat open now: the user may have switched while deleting.
    if (id === readHash()) setActiveId(null)
  }

  // Keep the newest message in view. While a reply streams in, only follow it if
  // the user is already at the bottom: if they scrolled up to read, leave them there.
  const endRef = useRef(null)
  const threadRef = useRef(null)
  useEffect(() => {
    const streaming = Boolean(chat.showPending?.reply)
    const el = threadRef.current
    if (streaming && el && el.scrollHeight - el.scrollTop - el.clientHeight > 150) return
    // 'auto' jumps instantly: smooth scrolling can't keep up with text arriving every frame.
    endRef.current?.scrollIntoView({ behavior: streaming ? 'auto' : 'smooth', block: 'end' })
  }, [chat.messages, chat.showPending])

  // Runs after the scroll-to-bottom above, so it wins. Waits until the message is on screen.
  useEffect(() => {
    if (focusId == null) return undefined
    const el = threadRef.current?.querySelector(`[data-message-id="${focusId}"]`)
    if (!el) return undefined
    el.scrollIntoView({ behavior: 'smooth', block: 'center' })
    el.classList.add('flash')
    setFocusId(null)
    const timer = setTimeout(() => el.classList.remove('flash'), 2500)
    return () => clearTimeout(timer)
  }, [focusId, chat.messages])

  const isEmpty = !chatId && !chat.showPending && !chat.error
  const busy = Boolean(chat.pending)

  return (
    <div className="app">
      <Sidebar
        {...sessions}
        activeId={activeId}
        open={sidebarOpen}
        dashboardActive={showDashboard}
        onOpenDashboard={() => openChat(DASHBOARD)}
        monitoringActive={showMonitoring}
        onOpenMonitoring={() => openChat(MONITORING)}
        user={user}
        page={page}
        onOpenPage={openChat}
        onLogout={onLogout}
        onNewChat={() => openChat(null)}
        onSelect={openChat}
        onRename={sessions.rename}
        onDelete={deleteChat}
        onClose={() => setSidebarOpen(false)}
      />

      {showDashboard ? (
        <Dashboard
          sessions={sessions.sessions}
          onOpenChat={openChat}
          onOpenSidebar={() => setSidebarOpen(true)}
        />
      ) : showMonitoring ? (
        <Monitoring onOpenChat={openChat} onOpenSidebar={() => setSidebarOpen(true)} />
      ) : page === USERS ? (
        <Users user={user} onOpenSidebar={() => setSidebarOpen(true)} />
      ) : page === IMPORTANT ? (
        <Important onOpenMessage={openMessage} onOpenSidebar={() => setSidebarOpen(true)} />
      ) : page === ACCOUNT ? (
        <Account user={user} onLogout={onLogout} onOpenSidebar={() => setSidebarOpen(true)} />
      ) : (
      <main className="chat">
        <header className="chat-header">
          <button className="icon-btn mobile-only" onClick={() => setSidebarOpen(true)} aria-label="Open chats">
            <MenuIcon />
          </button>
          <h1 className="chat-title">{active?.title ?? 'MoodGPT'}</h1>
          <MoodJourney messages={chat.messages} />
          <button className="icon-btn mobile-only" onClick={() => openChat(null)} aria-label="New chat">
            <PlusIcon />
          </button>
        </header>

        {healthError && <p className="banner error">Backend unreachable: {healthError}</p>}
        {health && !health.llm_configured && (
          <p className="banner warn">The LLM isn't configured. Add your keys to backend/.env.</p>
        )}

        <div className="thread" ref={threadRef}>
          {isEmpty ? (
            <EmptyState onPick={chat.send} disabled={busy} />
          ) : (
            <div className="thread-inner">
              {chat.loadingHistory && <p className="sub center">Loading chat…</p>}
              {chat.messages.map((m, i) => {
                // Only the latest exchange (a message and its reply) can be redone.
                const latest = !busy && isLatestExchange(chat.messages, i)
                const pair = m.role === 'user' ? [m, chat.messages[i + 1]] : [chat.messages[i - 1], m]
                return (
                  <Message
                    key={m.id}
                    message={m}
                    latest={i === chat.messages.length - 1}
                    replyTo={m.role === 'assistant' ? chat.messages[i - 1] : null}
                    onRegenerate={latest && m.role === 'assistant' ? () => chat.regenerate(...pair) : null}
                    onEdit={latest && m.role === 'user' ? (text) => chat.edit(...pair, text) : null}
                  />
                )
              })}
              {chat.showPending && (
                <>
                  {/* The mood arrives first, before the reply: show its badge straight away. */}
                  <Message
                    message={{ role: 'user', content: chat.showPending.text, sources: chat.showPending.sources, ...chat.showPending.mood }}
                    pending={!chat.showPending.mood}
                  />
                  {chat.showPending.reply ? (
                    <Message message={{ role: 'assistant', content: chat.showPending.reply }} streaming />
                  ) : (
                    <TypingIndicator status={chat.showPending.status} />
                  )}
                </>
              )}
              {chat.error && (
                <div className="banner error" role="alert">
                  <span>{chat.error.message}</span>
                  {chat.error.retry && (
                    <button onClick={chat.retry} disabled={busy}>
                      Retry
                    </button>
                  )}
                </div>
              )}
              <div ref={endRef} />
            </div>
          )}
        </div>

        <Composer onSend={chat.send} disabled={busy} chatKey={chatId ?? 'new'} />
      </main>
      )}

      {checkin.ready && (
        <div className="toast" role="status">
          <span>💙 MoodGPT is checking in on you.</span>
          <button className="primary" onClick={checkin.open}>Open</button>
          <button className="icon-btn" onClick={checkin.dismiss} aria-label="Dismiss">✕</button>
        </div>
      )}
    </div>
  )
}

// True for the last user message and the reply right after it, when the chat ends with that pair.
function isLatestExchange(messages, i) {
  const n = messages.length
  if (n < 2 || messages[n - 2].role !== 'user' || messages[n - 1].role !== 'assistant') return false
  return i >= n - 2
}

export default App
