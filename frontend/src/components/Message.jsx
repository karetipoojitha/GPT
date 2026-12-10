import { useEffect, useRef, useState } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { api } from '../api/client'
import { BrandMark, CheckIcon, CopyIcon, PencilIcon, RegenerateIcon, StarIcon, ThumbDownIcon, ThumbUpIcon } from './Icons'
import MoodBadge from './MoodBadge'
import { moodOf } from '../mood'

function CopyButton({ text }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* clipboard blocked: nothing to do */
    }
  }
  return (
    <button className="icon-btn" onClick={copy} aria-label="Copy reply" title={copied ? 'Copied' : 'Copy'}>
      {copied ? <CheckIcon /> : <CopyIcon />}
    </button>
  )
}

// ⭐ Mark a message as important. All marked messages are listed on the Important page.
// The star changes straight away and goes back if saving fails.
function StarButton({ message }) {
  const [important, setImportant] = useState(Boolean(message.important))
  const [saving, setSaving] = useState(false)
  const [failed, setFailed] = useState(false)
  if (message.id == null) return null // not saved yet (still being written)

  const toggle = async () => {
    if (saving) return
    const next = !important
    setSaving(true)
    setFailed(false)
    setImportant(next)
    try {
      await api.setImportant(message.id, next)
    } catch {
      setImportant(!next)
      setFailed(true)
    } finally {
      setSaving(false)
    }
  }
  const label = important ? 'Remove from important' : 'Mark as important'
  return (
    <>
      <button className={`icon-btn star${important ? ' on' : ''}`} onClick={toggle} disabled={saving}
        aria-pressed={important} aria-label={label} title={label}>
        <StarIcon filled={important} />
      </button>
      {failed && <span className="sub error-text">Couldn't save</span>}
    </>
  )
}

// 👍 / 👎 on a reply (Phase 7). Clicking the same thumb again removes it.
// After 👎 an optional box asks what went wrong; the comment shows on the Monitoring page.
function Feedback({ message }) {
  const [rating, setRating] = useState(message.rating ?? null)
  const [asking, setAsking] = useState(false)
  const [comment, setComment] = useState('')
  const [status, setStatus] = useState(null) // null | 'thanks' | 'error'
  const [saving, setSaving] = useState(false) // blocks a second click until the first is saved
  if (message.id == null) return null

  const rate = async (value) => {
    if (saving) return
    setSaving(true)
    const before = rating
    const next = rating === value ? null : value
    setRating(next) // update the button straight away, undo if saving fails
    setAsking(next === -1)
    setStatus(null)
    try {
      if (next === null) await api.clearFeedback(message.id)
      else await api.setFeedback(message.id, next)
      if (next === 1) setStatus('thanks')
    } catch {
      setRating(before)
      setAsking(false)
      setStatus('error')
    } finally {
      setSaving(false)
    }
  }

  const sendComment = async (e) => {
    e.preventDefault()
    try {
      await api.setFeedback(message.id, -1, comment)
      setAsking(false)
      setComment('')
      setStatus('thanks')
    } catch {
      setStatus('error')
    }
  }

  return (
    <>
      <button className="icon-btn" onClick={() => rate(1)} aria-pressed={rating === 1} disabled={saving}
        aria-label="Good reply" title="Good reply">
        <ThumbUpIcon />
      </button>
      <button className="icon-btn" onClick={() => rate(-1)} aria-pressed={rating === -1} disabled={saving}
        aria-label="Bad reply" title="Bad reply">
        <ThumbDownIcon />
      </button>
      {status === 'thanks' && <span className="sub">Thanks for the feedback</span>}
      {status === 'error' && <span className="sub error-text">Couldn't save feedback</span>}
      {asking && (
        <form className="feedback-form" onSubmit={sendComment}>
          <input
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            maxLength={1000}
            placeholder="What went wrong? (optional)"
            aria-label="What went wrong with this reply"
            autoFocus
          />
          <button type="submit" disabled={!comment.trim()}>Send</button>
          <button type="button" onClick={() => setAsking(false)}>Skip</button>
        </form>
      )}
    </>
  )
}

// Links in replies open in a new tab, so the chat stays open.
// Code blocks (only sent when the user asks for code) are shown formatted, with their own Copy button.
const markdownComponents = {
  a: (props) => <a {...props} target="_blank" rel="noreferrer" />,
  pre: CodeBlock,
}

function CodeBlock({ children, node: _node, ...props }) {
  const [copied, setCopied] = useState(false)
  // children is the <code> element; its text is the code itself.
  const code = String(children?.props?.children ?? '').replace(/\n$/, '')
  const language = /language-(\w+)/.exec(children?.props?.className ?? '')?.[1]
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      /* clipboard blocked: nothing to do */
    }
  }
  return (
    <div className="code-block">
      <div className="code-head">
        <span>{language ?? 'code'}</span>
        <button onClick={copy} aria-label="Copy code">{copied ? 'Copied' : 'Copy code'}</button>
      </div>
      <pre {...props}>{children}</pre>
    </div>
  )
}

// "1.7 s · 813 tokens" plus the tone that was chosen for the user's mood.
// Shown under any reply to a message that mentions suicide or self-harm (support_type "crisis").
// The app adds this itself, so the numbers are always there, whatever the AI wrote.
// Check these numbers now and then: helplines change.
const HELPLINES = [
  { name: 'Tele-MANAS (India, free, 24/7)', number: '14416', alt: '1-800-891-4416' },
  { name: 'Emergency (India)', number: '112' },
]

function SupportCard() {
  return (
    <aside className="support-card" role="note" aria-label="Support and helplines">
      <p className="support-title">💙 You don't have to go through this alone</p>
      <p>If you're thinking about hurting yourself, please reach out to someone right now. Talking helps.</p>
      <ul>
        {HELPLINES.map((h) => (
          <li key={h.number}>
            {h.name}: <a href={`tel:${h.number}`}>{h.number}</a>
            {h.alt && <> or <a href={`tel:${h.alt.replaceAll('-', '')}`}>{h.alt}</a></>}
          </li>
        ))}
        <li>
          Outside India: find a free helpline at{' '}
          <a href="https://findahelpline.com" target="_blank" rel="noreferrer">findahelpline.com</a>
        </li>
      </ul>
      <p className="sub">If you're in immediate danger, call your local emergency number.</p>
    </aside>
  )
}

function ReplyMeta({ message, replyTo }) {
  const parts = []
  if (message.latency_ms != null) parts.push(`${(message.latency_ms / 1000).toFixed(1)} s`)
  if (message.total_tokens != null) {
    const split = message.prompt_tokens != null ? ` (${message.prompt_tokens} in, ${message.completion_tokens} out)` : ''
    parts.push(`${message.total_tokens} tokens${split}`)
  }
  // The technical numbers stay out of the way: they show when hovering the tone.
  const details = [message.model && `Model: ${message.model}`, parts.join(' · ')].filter(Boolean).join(' · ')
  return (
    <span className="reply-meta">
      {replyTo?.emotion && (
        <span className="tone" title={details || undefined}>Tone: {moodOf(replyTo.emotion).tone}</span>
      )}
      {message.support_type === 'check_in' && (
        <span className="check-in" title="You've seemed to be having a hard time for a few messages, so MoodGPT checked in on you.">
          💙 Check-in
        </span>
      )}
      {!replyTo?.emotion && details && <span className="tone" title={details}>Details</span>}
    </span>
  )
}

const MAX_LENGTH = 4000 // same limit as the backend (MAX_MESSAGE_LENGTH)

// Change a sent message in place. Enter sends, Shift+Enter adds a line, Escape cancels.
function EditBox({ initial, onSave, onCancel }) {
  const [text, setText] = useState(initial)
  const ref = useRef(null)
  useEffect(() => {
    const el = ref.current
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px` // grow with the text
  }, [text])
  useEffect(() => {
    const el = ref.current
    el.focus()
    el.setSelectionRange(el.value.length, el.value.length) // cursor at the end
  }, [])

  const trimmed = text.trim()
  const tooLong = trimmed.length > MAX_LENGTH
  const canSave = trimmed.length > 0 && !tooLong
  const save = (e) => {
    e?.preventDefault()
    if (canSave) onSave(trimmed)
  }
  return (
    <form className="edit-box" onSubmit={save}>
      <textarea
        ref={ref}
        value={text}
        rows={1}
        aria-label="Edit your message"
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') onCancel()
          else if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) save(e)
        }}
      />
      {tooLong && <p className="sub error-text">Too long: {trimmed.length} / {MAX_LENGTH} characters</p>}
      <div className="edit-actions">
        <button type="button" className="plain" onClick={onCancel}>Cancel</button>
        <button type="submit" className="primary" disabled={!canSave}>Send</button>
      </div>
    </form>
  )
}

const SOURCE_ICONS = { youtube: '▶', pdf: '📄', docx: '📝', csv: '📊', text: '📄', image: '🖼️', web: '🔗' }

function hostOf(url) {
  try {
    return new URL(url).hostname.replace(/^www\./, '')
  } catch {
    return url
  }
}

// The links MoodGPT read for this message, with a warning when one couldn't be read
// completely. The reason is in the tooltip and in the reply itself.
function Sources({ sources }) {
  if (!sources?.length) return null
  return (
    <ul className="sources" aria-label="Links read">
      {sources.map((s) => {
        const problem = !s.ok || s.truncated
        return (
          <li key={s.url} className={`source${s.ok ? '' : ' failed'}`} title={s.note ?? 'Read in full'}>
            <span aria-hidden="true">{SOURCE_ICONS[s.kind] ?? '🔗'}</span>
            {s.source === 'file' ? (
              <span className="source-name">{s.url}</span>
            ) : (
              <a href={s.url} target="_blank" rel="noreferrer">{s.title || hostOf(s.url)}</a>
            )}
            {problem && (
              <span className="source-note">{s.ok ? 'partly read' : "couldn't read"}</span>
            )}
          </li>
        )
      })}
    </ul>
  )
}

function UserMessage({ message, pending, onEdit }) {
  const [editing, setEditing] = useState(false)
  if (editing && onEdit) {
    return (
      <div className="msg user editing">
        <EditBox
          initial={message.content}
          onCancel={() => setEditing(false)}
          onSave={(text) => {
            setEditing(false)
            onEdit(text)
          }}
        />
      </div>
    )
  }
  return (
    <div className={`msg user${pending ? ' pending' : ''}`} data-message-id={message.id}>
      <div className="bubble">{message.content}</div>
      <Sources sources={message.sources} />
      <div className="user-meta">
        {!pending && <StarButton message={message} />}
        {onEdit && (
          <button className="icon-btn" onClick={() => setEditing(true)} aria-label="Edit message" title="Edit and resend">
            <PencilIcon />
          </button>
        )}
        {pending ? <span className="sub">Reading your mood…</span> : <MoodBadge message={message} />}
      </div>
    </div>
  )
}

// streaming: the reply is still being written, so it has no buttons yet (nothing is saved).
// onRegenerate / onEdit are only given for the latest exchange (redoing older ones isn't supported).
// latest: the newest message in the chat; its buttons always show (older ones show them on hover).
export default function Message({ message, pending = false, streaming = false, latest = false, replyTo = null, onRegenerate = null, onEdit = null }) {
  if (message.role === 'user') return <UserMessage message={message} pending={pending} onEdit={onEdit} />
  return (
    <div className={`msg assistant${streaming ? ' streaming' : ''}${latest ? ' latest' : ''}`} data-message-id={message.id}>
      <div className="avatar" aria-hidden="true"><BrandMark size={28} /></div>
      <div className="assistant-body" aria-busy={streaming || undefined}>
        <div className="markdown">
          {/* react-markdown builds React elements, never raw HTML, so replies can't inject scripts. */}
          <ReactMarkdown remarkPlugins={[remarkGfm]} components={markdownComponents}>
            {message.content}
          </ReactMarkdown>
        </div>
        {message.support_type === 'crisis' && <SupportCard />}
        {message.support_type === 'daily_checkin' || message.support_type === 'follow_up' ? (
          // MoodGPT started this chat itself: there's no question to rate or regenerate.
          <div className="msg-actions">
            <StarButton message={message} />
            <span className="reply-meta">
              {message.support_type === 'follow_up' ? (
                <span className="check-in" title="Yesterday seemed hard, so MoodGPT checked in. You can turn this off under Account.">
                  💙 Checking in after yesterday
                </span>
              ) : (
                <span className="check-in" title="Your daily mood check-in. Change its time under Account.">
                  💙 Daily check-in
                </span>
              )}
            </span>
          </div>
        ) : !streaming && (
          <div className="msg-actions">
            <CopyButton text={message.content} />
            <StarButton message={message} />
            {onRegenerate && (
              <button className="icon-btn" onClick={onRegenerate} aria-label="Regenerate reply" title="Regenerate">
                <RegenerateIcon />
              </button>
            )}
            <Feedback message={message} />
            <ReplyMeta message={message} replyTo={replyTo} />
          </div>
        )}
      </div>
    </div>
  )
}

// status: what's happening before the reply starts, e.g. "Reading the link…".
export function TypingIndicator({ status = null }) {
  return (
    <div className="msg assistant">
      <div className="avatar" aria-hidden="true"><BrandMark size={28} /></div>
      <div className="typing" role="status" aria-label={status ?? 'MoodGPT is replying'}>
        <span /><span /><span />
        {status && <em className="typing-status">{status}</em>}
      </div>
    </div>
  )
}
