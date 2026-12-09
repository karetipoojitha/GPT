import { useEffect, useRef, useState } from 'react'
import { useLiveMood } from '../hooks/useLiveMood'
import { moodOf, pct } from '../mood'
import { SendIcon } from './Icons'

const MAX_LENGTH = 4000 // same limit as the backend (MAX_MESSAGE_LENGTH)

// The message box: grows with the text, Enter sends, Shift+Enter adds a line.
export default function Composer({ onSend, disabled, chatKey }) {
  const [text, setText] = useState('')
  const ref = useRef(null)

  // Grow the box with its content, up to a limit set in CSS.
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [text])

  // Put the cursor in the box when a chat is opened.
  useEffect(() => {
    ref.current?.focus()
  }, [chatKey])

  const live = useLiveMood(text)
  const trimmed = text.trim()
  const tooLong = trimmed.length > MAX_LENGTH
  const canSend = !disabled && trimmed.length > 0 && !tooLong

  const submit = (e) => {
    e?.preventDefault()
    if (!canSend) return
    onSend(trimmed)
    setText('')
  }

  return (
    <form className="composer" onSubmit={submit}>
      {live.mood && (
        <p className={`live-mood${live.stale ? ' stale' : ''}`} aria-live="polite">
          <span className="sub">Mood so far:</span>
          <span className={`mood mood-${live.mood.emotion.toLowerCase()}`}>
            <span aria-hidden="true">{moodOf(live.mood.emotion).emoji}</span>
            {live.mood.emotion} {pct(live.mood.emotion_confidence)}
          </span>
          <span className={`sentiment sentiment-${live.mood.sentiment.toLowerCase()}`}>
            {live.mood.sentiment} {pct(live.mood.sentiment_confidence)}
          </span>
          <span className="sub">Reply tone: {moodOf(live.mood.emotion).tone.toLowerCase()}</span>
        </p>
      )}
      <div className="composer-box">
        <textarea
          id="message-input"
          ref={ref}
          rows={1}
          value={text}
          placeholder="Message MoodGPT"
          aria-label="Message MoodGPT"
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            // isComposing: don't send while typing with an IME (e.g. Japanese input).
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
          }}
        />
        <button type="submit" className="send" disabled={!canSend} aria-label="Send message">
          <SendIcon />
        </button>
      </div>
      <p className={`composer-hint${tooLong ? ' error' : ''}`}>
        {tooLong
          ? `Too long: ${trimmed.length} / ${MAX_LENGTH} characters`
          : 'MoodGPT adapts its tone to your mood. It can make mistakes.'}
      </p>
    </form>
  )
}
