import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api/client'

// Stands for the "New chat" screen, before the chat exists in the database.
const NEW_CHAT = 'new'

/**
 * The conversation that is open on screen.
 *
 * Every piece of state remembers which chat it belongs to (`id`). What the
 * screen shows is then *derived* from the open chat. So a reply that arrives
 * after the user has opened another chat lands in its own chat, never in the
 * wrong one, and switching chats needs no clean-up.
 *
 * - `history` holds the messages the backend has saved.
 * - While a reply is on its way, `pending` holds the user's text so it shows
 *   straight away (an "optimistic" message) with a typing indicator. The reply
 *   streams in: `pending.mood` arrives first, then `pending.reply` grows as the
 *   AI writes. When it's done, the saved messages replace `pending`.
 * - Like ChatGPT, a chat is only created when its first message is sent.
 */
export function useChat({ activeId, setActiveId, upsertSession }) {
  const [history, setHistory] = useState({ id: null, messages: [] })
  const [pending, setPending] = useState(null) // { id, text, mood, reply }
  const [error, setError] = useState(null) // { id, message, retryText? }
  // Set when we create a chat ourselves: it's empty, so there's nothing to load.
  const justCreatedRef = useRef(null)

  // Load the chat's saved messages whenever another chat is opened.
  useEffect(() => {
    if (!activeId) return undefined
    if (justCreatedRef.current === activeId) {
      justCreatedRef.current = null // skip once; reopening it later loads normally
      return undefined
    }
    let cancelled = false
    api
      .getSession(activeId)
      .then((detail) => {
        if (!cancelled) setHistory({ id: activeId, messages: detail.messages ?? [] })
      })
      .catch((err) => {
        if (cancelled) return
        if (err.status === 404) setActiveId(null) // deleted or wrong link: go to a new chat
        else setError({ id: activeId, message: err.message })
      })
    return () => {
      cancelled = true // the user switched again before this one loaded
    }
  }, [activeId, setActiveId])

  const send = useCallback(
    async (text) => {
      if (pending) return
      setError(null)
      let id = activeId
      let replyText = ''
      let frame = 0
      // Change the pending message, unless it has already finished.
      const update = (changes) => setPending((p) => (p && p.id === id ? { ...p, ...changes } : p))
      setPending({ id: id ?? NEW_CHAT, text })
      try {
        if (!id) {
          const session = await api.createSession()
          id = session.id
          justCreatedRef.current = id
          upsertSession(session)
          setHistory({ id, messages: [] })
          setPending({ id, text })
          setActiveId(id)
        }
        const result = await api.streamMessage(id, text, {
          onMood: (mood) => update({ mood }),
          onToken: (piece) => {
            replyText += piece
            // Pieces can arrive faster than the screen redraws. Collect them and
            // update the screen at most once per frame (about 60 times a second).
            frame ||= requestAnimationFrame(() => {
              frame = 0
              update({ reply: replyText })
            })
          },
        })
        upsertSession(result.session) // new title and count; moves it to the top
        setHistory((prev) => {
          if (prev.id !== id) return prev
          // If the chat was reopened while waiting, the reload may already include
          // this exchange: only add messages that aren't there yet.
          const have = new Set(prev.messages.map((m) => m.id))
          const fresh = [result.user_message, result.assistant_message].filter((m) => !have.has(m.id))
          return { id, messages: [...prev.messages, ...fresh] }
        })
      } catch (err) {
        // The backend saves nothing when a reply fails, so retrying is safe.
        setError({ id: id ?? NEW_CHAT, message: err.message, retryText: text })
      } finally {
        cancelAnimationFrame(frame) // a screen update still waiting would bring the reply back
        setPending(null)
      }
    },
    [activeId, pending, setActiveId, upsertSession],
  )

  const here = activeId ?? NEW_CHAT
  const visibleError = error?.id === here ? error : null
  return {
    messages: history.id === activeId ? history.messages : [],
    loadingHistory: Boolean(activeId) && history.id !== activeId && !visibleError,
    pending, // any chat: used to block sending a second message at once
    showPending: pending?.id === here ? pending : null,
    error: visibleError,
    send,
  }
}
