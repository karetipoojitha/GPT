import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import { useLiveMood } from '../hooks/useLiveMood'
import { MAX_SECONDS, useVoiceRecorder } from '../hooks/useVoiceRecorder'
import { moodOf, pct } from '../mood'
import { MicIcon, PaperclipIcon, SendIcon, StopIcon } from './Icons'

const MAX_LENGTH = 4000 // same limit as the backend (MAX_MESSAGE_LENGTH)
const MAX_FILES = 2 // same limit as the backend
const MAX_FILE_BYTES = 10_000_000 // same limit as the backend (FILE_MAX_BYTES)
const ACCEPT = '.pdf,.docx,.txt,.md,.csv,.tsv,.json,.log,.png,.jpg,.jpeg,.webp'
const DEFAULT_QUESTION = 'Explain what this file contains.'
let nextKey = 0

// One attached file: read by the backend as soon as it's picked, so problems
// (a scanned PDF, an old .doc) show before sending.
function FileChip({ file, onRemove }) {
  const { name, status, result, error } = file
  let detail = 'Reading… (pictures and scanned PDFs take a few seconds)'
  if (status === 'error') detail = error
  else if (status === 'ready' && !result.ok) detail = result.note
  else if (status === 'ready') detail = result.note ?? 'Ready'
  const failed = status === 'error' || (status === 'ready' && !result.ok)
  return (
    <li className={`file-chip${failed ? ' failed' : ''}`} title={detail}>
      <span className="file-name">{name}</span>
      <span className="file-detail">{failed ? "can't be read" : status === 'reading' ? 'reading…' : result.truncated ? 'partly read' : '✓'}</span>
      <button type="button" className="icon-btn" onClick={onRemove} aria-label={`Remove ${name}`}>✕</button>
    </li>
  )
}

const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`

// The message box: grows with the text, Enter sends, Shift+Enter adds a line.
// 📎 (or dropping files on it) attaches files; 🎤 records a voice message, which is turned
// into text in the box, so it can be checked before sending.
export default function Composer({ onSend, disabled, chatKey }) {
  const [text, setText] = useState('')
  const [files, setFiles] = useState([]) // { key, name, status: 'reading' | 'ready' | 'error', result?, error? }
  const [dragging, setDragging] = useState(false)
  const ref = useRef(null)
  const picker = useRef(null)
  const voice = useVoiceRecorder((spoken) => {
    setText((current) => (current.trim() ? `${current.trimEnd()} ${spoken}` : spoken))
    ref.current?.focus()
  })
  const recording = voice.state === 'recording'
  const transcribing = voice.state === 'transcribing'

  // Grow the box with its content, up to a limit set in CSS.
  useEffect(() => {
    const el = ref.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [text])

  // Put the cursor in the box when a chat is opened; files belong to the chat they were added in.
  useEffect(() => {
    ref.current?.focus()
    setFiles([])
  }, [chatKey])

  const addFiles = (list) => {
    const room = MAX_FILES - files.length
    for (const file of Array.from(list).slice(0, Math.max(room, 0))) {
      const key = ++nextKey
      const set = (changes) => setFiles((all) => all.map((f) => (f.key === key ? { ...f, ...changes } : f)))
      if (file.size > MAX_FILE_BYTES) {
        setFiles((all) => [...all, { key, name: file.name, status: 'error', error: 'The file is too big (the limit is 10 MB).' }])
        continue
      }
      setFiles((all) => [...all, { key, name: file.name, status: 'reading' }])
      api
        .readFile(file)
        .then((result) => set({ status: 'ready', result }))
        .catch((err) => set({ status: 'error', error: err.message }))
    }
  }

  const live = useLiveMood(text)
  const trimmed = text.trim()
  const tooLong = trimmed.length > MAX_LENGTH
  const reading = files.some((f) => f.status === 'reading')
  const canSend = !disabled && !tooLong && !reading && voice.state === 'idle' && (trimmed.length > 0 || files.length > 0)

  const submit = (e) => {
    e?.preventDefault()
    if (!canSend) return
    // Files that couldn't be read are sent too (without text, with the reason), so the
    // reply can explain the problem instead of saying it can't see a file.
    const payload = files.map((f) =>
      f.status === 'ready'
        ? { name: f.result.name, kind: f.result.kind, title: f.result.title, text: f.result.text, truncated: f.result.truncated, note: f.result.note }
        : { name: f.name, kind: 'file', text: '', note: f.error },
    )
    onSend(trimmed || DEFAULT_QUESTION, payload)
    setText('')
    setFiles([])
  }

  return (
    <form
      className="composer"
      onSubmit={submit}
      onDragOver={(e) => {
        if (!e.dataTransfer.types.includes('Files')) return
        e.preventDefault()
        setDragging(true)
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        if (!e.dataTransfer.files.length) return
        e.preventDefault()
        setDragging(false)
        addFiles(e.dataTransfer.files)
      }}
    >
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
      <div className={`composer-box${dragging ? ' dragging' : ''}`}>
        {files.length > 0 && (
          <ul className="file-chips" aria-label="Attached files">
            {files.map((f) => (
              <FileChip key={f.key} file={f} onRemove={() => setFiles((all) => all.filter((x) => x.key !== f.key))} />
            ))}
          </ul>
        )}
        <div className="composer-row">
          <button
            type="button"
            className="icon-btn attach"
            onClick={() => picker.current?.click()}
            disabled={files.length >= MAX_FILES}
            aria-label="Attach a file"
            title={files.length >= MAX_FILES ? `At most ${MAX_FILES} files` : 'Attach a PDF, Word, text or CSV file'}
          >
            <PaperclipIcon />
          </button>
          <input
            ref={picker}
            type="file"
            accept={ACCEPT}
            multiple
            hidden
            onChange={(e) => {
              addFiles(e.target.files)
              e.target.value = '' // so picking the same file again still works
            }}
          />
          {recording ? (
            <div className="recording" role="status" aria-live="polite">
              <span className="rec-dot" aria-hidden="true" />
              Recording {clock(voice.seconds)} <span className="sub">/ {clock(MAX_SECONDS)}</span>
              <button type="button" className="link" onClick={voice.cancel}>Cancel</button>
            </div>
          ) : (
          <textarea
            id="message-input"
            ref={ref}
            rows={1}
            value={text}
            placeholder={files.length ? 'Ask about the file (or just send)' : 'Message MoodGPT'}
            aria-label="Message MoodGPT"
            onChange={(e) => {
              setText(e.target.value)
              voice.error && voice.clearError()
            }}
            onKeyDown={(e) => {
              // isComposing: don't send while typing with an IME (e.g. Japanese input).
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) submit(e)
            }}
            readOnly={transcribing}
          />
          )}
          {voice.supported && (
            <button
              type="button"
              className={`icon-btn mic${recording ? ' active' : ''}`}
              onClick={recording ? voice.stop : voice.start}
              disabled={disabled || transcribing}
              aria-label={recording ? 'Stop recording' : 'Record a voice message'}
              title={recording ? 'Stop and turn into text' : transcribing ? 'Turning your voice into text…' : 'Record a voice message'}
            >
              {recording ? <StopIcon /> : transcribing ? <span className="spinner" aria-hidden="true" /> : <MicIcon />}
            </button>
          )}
          <button type="submit" className="send" disabled={!canSend} aria-label="Send message">
            <SendIcon />
          </button>
        </div>
      </div>
      <p className={`composer-hint${tooLong || voice.error ? ' error' : ''}`}>
        {tooLong
          ? `Too long: ${trimmed.length} / ${MAX_LENGTH} characters`
          : voice.error
            ? voice.error
            : transcribing
              ? 'Turning your voice into text…'
              : 'MoodGPT adapts its tone to your mood. It can make mistakes.'}
      </p>
    </form>
  )
}
