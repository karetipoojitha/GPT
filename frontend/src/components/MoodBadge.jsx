import { useState } from 'react'
import { EMOTION_ORDER, SENTIMENT_ORDER, moodOf, pct } from '../mood'

// One row per label: name, a bar as wide as the score, and the percentage.
function ScoreBars({ title, scores, order, winner }) {
  if (!scores) return null
  const labels = order.filter((k) => k in scores)
  return (
    <div className="scores">
      <h4>{title}</h4>
      {labels.map((label) => (
        <div key={label} className={`score-row${label === winner ? ' win' : ''}`}>
          <span>{label}</span>
          <span className="score-track">
            <span className={`score-fill mood-${label.toLowerCase()}`} style={{ width: `${scores[label] * 100}%` }} />
          </span>
          <span className="score-num">{pct(scores[label])}</span>
        </div>
      ))}
    </div>
  )
}

/**
 * The sentiment analysis of one user message, from the Hugging Face models:
 * a one-line summary, and on request the full scores behind it.
 */
export default function MoodBadge({ message }) {
  const [open, setOpen] = useState(false)
  if (!message.emotion) return null
  const { emoji } = moodOf(message.emotion)

  return (
    <div className="analysis">
      <div className="analysis-line">
        {/* One pill: the emotion, then the sentiment. Confidence shows on hover. */}
        <span className={`mood mood-${message.emotion.toLowerCase()}`}
          title={`Emotion ${message.emotion} ${pct(message.emotion_confidence)} · Sentiment ${message.sentiment} ${pct(message.sentiment_confidence)}`}>
          <span aria-hidden="true">{emoji}</span>
          {message.emotion}
          {/* "Neutral · Neutral" says nothing new: the sentiment only shows when it adds something. */}
          {message.sentiment !== message.emotion && (
            <span className={`mood-sentiment sentiment-${message.sentiment.toLowerCase()}`}>· {message.sentiment}</span>
          )}
        </span>
        {message.emotion_scores && (
          <button className="link-btn" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
            {open ? 'Hide analysis' : 'Show analysis'}
          </button>
        )}
      </div>
      {open && (
        <div className="analysis-panel">
          <ScoreBars title="Sentiment" scores={message.sentiment_scores} order={SENTIMENT_ORDER} winner={message.sentiment} />
          <ScoreBars title="Emotion" scores={message.emotion_scores} order={EMOTION_ORDER} winner={message.emotion} />
          {message.top_raw_emotions?.length > 0 && (
            <p className="raw">
              Raw model labels (GoEmotions):{' '}
              {message.top_raw_emotions.map((r) => `${r.label} ${pct(r.score)}`).join(', ')}
            </p>
          )}
        </div>
      )}
    </div>
  )
}
