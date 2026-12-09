import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api/client'

const EVERY = 5 * 60 * 1000 // look again every 5 minutes while the app is open

/**
 * The daily mood check-in, seen from the browser.
 *
 * There's no server push: the app asks the backend "is my check-in due?" when it
 * opens, when you come back to the tab, and every 5 minutes. The backend makes at
 * most one check-in chat a day, so asking often is harmless.
 *
 * When one is made: on the empty "New chat" screen it opens straight away;
 * anywhere else a small notice offers to open it, so it never interrupts you.
 */
export function useDailyCheckin({ upsertSession, activeId, setActiveId }) {
  const [ready, setReady] = useState(null) // the new check-in chat, until opened or dismissed
  // The latest values, for the timer and focus handler (they outlive a single render).
  const latest = useRef({ activeId, upsertSession, setActiveId })
  useEffect(() => {
    latest.current = { activeId, upsertSession, setActiveId }
  })

  useEffect(() => {
    let stopped = false
    const look = async () => {
      try {
        const { session } = await api.checkinToday()
        if (stopped || !session) return
        const { activeId: open, upsertSession: upsert, setActiveId: go } = latest.current
        upsert(session) // shows it at the top of the chat list
        if (open === null) go(session.id)
        else setReady(session)
      } catch {
        /* backend unreachable or logged out: other parts of the app already say so */
      }
    }
    look()
    const timer = setInterval(look, EVERY)
    const onVisible = () => document.visibilityState === 'visible' && look()
    document.addEventListener('visibilitychange', onVisible)
    return () => {
      stopped = true
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [])

  return {
    ready: Boolean(ready) && ready.id !== activeId, // already looking at it: no notice needed
    open: useCallback(() => {
      if (ready) latest.current.setActiveId(ready.id)
      setReady(null)
    }, [ready]),
    dismiss: useCallback(() => setReady(null), []),
  }
}
