import { BrandMark } from './Icons'

// The "New chat" screen, with example prompts in different moods.
const SUGGESTIONS = [
  { mood: 'Confused', text: "I don't understand how decorators work in Python" },
  { mood: 'Frustrated', text: 'My code keeps crashing and I have tried everything, this is so annoying' },
  { mood: 'Happy', text: 'I just got my first internship offer!' },
  { mood: 'Sad', text: "I'm feeling low because my exam didn't go well" },
]

export default function EmptyState({ onPick, disabled }) {
  return (
    <div className="empty">
      <div className="empty-mark"><BrandMark size={52} /></div>
      <h1>How are you feeling today?</h1>
      <p>Ask anything. MoodGPT reads the mood of each message and adjusts its tone to match.</p>
      <div className="suggestions">
        {SUGGESTIONS.map((s) => (
          <button key={s.text} onClick={() => onPick(s.text)} disabled={disabled}>
            <span className={`mood mood-${s.mood.toLowerCase()}`}>
              <span className="mood-dot" aria-hidden="true" />
              {s.mood}
            </span>
            <span>{s.text}</span>
          </button>
        ))}
      </div>
    </div>
  )
}
