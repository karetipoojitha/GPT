import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client'

/**
 * The list of chats shown in the sidebar.
 *
 * The backend returns them most recently updated first, and every change we
 * make locally keeps that order, so the sidebar never needs a full reload.
 */
export function useSessions() {
  const [sessions, setSessions] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(null)

  // Load the list once, when the app opens.
  useEffect(() => {
    let cancelled = false
    api
      .listSessions()
      .then((list) => !cancelled && setSessions(list))
      .catch((err) => !cancelled && setError(err.message))
      .finally(() => !cancelled && setLoading(false))
    return () => {
      cancelled = true
    }
  }, [])

  // A chat was created or just received a message: put it at the top.
  const upsert = useCallback((session) => {
    setSessions((prev) => [session, ...prev.filter((s) => s.id !== session.id)])
  }, [])

  const rename = useCallback(async (id, title) => {
    const updated = await api.renameSession(id, title)
    setSessions((prev) => prev.map((s) => (s.id === id ? updated : s)))
  }, [])

  const remove = useCallback(async (id) => {
    await api.deleteSession(id)
    setSessions((prev) => prev.filter((s) => s.id !== id))
  }, [])

  return { sessions, loading, error, upsert, rename, remove }
}
