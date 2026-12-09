import { useEffect, useState } from 'react'
import { api } from '../api/client'

const DELAY_MS = 600 // wait for a pause in typing before analysing
const MIN_LENGTH = 3

/**
 * Sentiment analysis of the text being typed, before it is sent.
 *
 * "Debouncing": each keystroke restarts a 600 ms timer, so /api/analyze is
 * only called once the user pauses, not on every key.
 * Returns { mood, stale }: `stale` is true while the text has changed since
 * the last analysis (a new one is on its way).
 */
export function useLiveMood(text, enabled = true) {
  const [result, setResult] = useState(null) // { text, mood }
  const trimmed = text.trim()
  const active = enabled && trimmed.length >= MIN_LENGTH

  useEffect(() => {
    if (!active) return undefined
    let cancelled = false
    const timer = setTimeout(() => {
      api
        .analyze(trimmed)
        .then((mood) => !cancelled && setResult({ text: trimmed, mood }))
        .catch(() => {
          /* preview only: ignore errors, sending still works */
        })
    }, DELAY_MS)
    return () => {
      cancelled = true // a newer keystroke replaces this request
      clearTimeout(timer)
    }
  }, [trimmed, active])

  if (!active || !result) return { mood: null, stale: false }
  return { mood: result.mood, stale: result.text !== trimmed }
}
