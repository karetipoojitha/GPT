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
 * - The latest exchange can be redone: `regenerate` asks again, `edit` changes
 *   the question first. The new exchange replaces the old one once it's saved.
 */
export function useChat({ activeId, setActiveId, upsertSession }) {
  const [history, setHistory] = useState({ id: null, messages: [] })
  const [pending, setPending] = useState(null) // { id, text, mood, reply }
  const [error, setError] = useState(null) // { id, message, retry? }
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

  // Send a new message (with any attached files), or (with `redo`) replace the chat's
  // latest exchange: redo = { userId, replyId, message } where message null means
  // "same question again". A redone message keeps its files on the backend.
  const run = useCallback(
    async (text, redo = null, files = []) => {
      if (pending) return
      setError(null)
      let id = activeId
      let replyText = ''
      let frame = 0
      // Change the pending message, unless it has already finished.
      const update = (changes) => setPending((p) => (p && p.id === id ? { ...p, ...changes } : p))
      // While redoing, the old exchange is hidden; it comes back if the redo fails.
      const replaces = redo ? [redo.userId, redo.replyId] : null
      // Files show under the pending message straight away, like after it's saved.
      const sources = files.map((f) => ({ url: f.name, kind: f.kind, title: f.title, ok: Boolean(f.text), truncated: f.truncated, note: f.note, source: 'file' }))
      setPending({ id: id ?? NEW_CHAT, text, replaces, sources })
      try {
        if (!id) {
          const session = await api.createSession()
          id = session.id
          justCreatedRef.current = id
          upsertSession(session)
          setHistory({ id, messages: [] })
          setPending({ id, text, sources })
          setActiveId(id)
        }
        const handlers = {
          onMood: (mood) => update({ mood }),
          onStatus: (status) => update({ status }),
          onToken: (piece) => {
            replyText += piece
            // Pieces can arrive faster than the screen redraws. Collect them and
            // update the screen at most once per frame (about 60 times a second).
            frame ||= requestAnimationFrame(() => {
              frame = 0
              update({ reply: replyText })
            })
          },
        }
        const result = redo
          ? await api.redoMessage(id, redo.replyId, redo.message, handlers)
          : await api.streamMessage(id, text, files, handlers)
        upsertSession(result.session) // new title and count; moves it to the top
        setHistory((prev) => {
          if (prev.id !== id) return prev
          const kept = prev.messages.filter((m) => !replaces?.includes(m.id))
          // If the chat was reopened while waiting, the reload may already include
          // this exchange: only add messages that aren't there yet.
          const have = new Set(kept.map((m) => m.id))
          const fresh = [result.user_message, result.assistant_message].filter((m) => !have.has(m.id))
          return { id, messages: [...kept, ...fresh] }
        })
      } catch (err) {
        if (err.status === 409) {
          // The chat changed meanwhile (e.g. in another tab): show its newest messages.
          // Retrying the same redo would fail again, so no Retry button.
          setError({ id, message: err.message })
          api.getSession(id).then((detail) => setHistory({ id, messages: detail.messages ?? [] }), () => {})
        } else {
          // The backend saves nothing when a reply fails, so retrying is safe.
          setError({ id: id ?? NEW_CHAT, message: err.message, retry: { text, redo, files } })
        }
      } finally {
        cancelAnimationFrame(frame) // a screen update still waiting would bring the reply back
        setPending(null)
      }
    },
    [activeId, pending, setActiveId, upsertSession],
  )

  const send = useCallback((text, files = []) => run(text, null, files), [run])
  // Ask for a new answer to the same question.
  const regenerate = useCallback(
    (userMessage, reply) => run(userMessage.content, { userId: userMessage.id, replyId: reply.id, message: null }),
    [run],
  )
  // Change the question and get a new answer to it.
  const edit = useCallback(
    (userMessage, reply, text) => run(text, { userId: userMessage.id, replyId: reply.id, message: text }),
    [run],
  )

  const here = activeId ?? NEW_CHAT
  const visibleError = error?.id === here ? error : null
  const showPending = pending?.id === here ? pending : null
  const messages = history.id === activeId ? history.messages : []
  return {
    messages: showPending?.replaces ? messages.filter((m) => !showPending.replaces.includes(m.id)) : messages,
    loadingHistory: Boolean(activeId) && history.id !== activeId && !visibleError,
    pending, // any chat: used to block sending a second message at once
    showPending,
    error: visibleError,
    retry: () => visibleError?.retry && run(visibleError.retry.text, visibleError.retry.redo, visibleError.retry.files),
    send,
    regenerate,
    edit,
  }
}
