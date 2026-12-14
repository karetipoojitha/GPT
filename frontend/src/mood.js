// Shared display info for MoodGPT's six emotions.
// `tone` summarises the guidance the backend gives the LLM for that emotion
// (see backend/app/services/chat/prompts.py, EMOTION_GUIDANCE).
export const MOODS = {
  Happy: { emoji: '😊', tone: 'Warm and upbeat' },
  Sad: { emoji: '😢', tone: 'Gentle and patient' },
  Angry: { emoji: '😠', tone: 'Calm, respectful and concise' },
  Frustrated: { emoji: '😤', tone: 'Step-by-step, straight to the fix' },
  Confused: { emoji: '😕', tone: 'Simple, with an example' },
  Neutral: { emoji: '😐', tone: 'Friendly and clear' },
}

export const SENTIMENT_ORDER = ['Positive', 'Neutral', 'Negative']
export const EMOTION_ORDER = ['Happy', 'Sad', 'Angry', 'Frustrated', 'Confused', 'Neutral']

export const moodOf = (emotion) => MOODS[emotion] ?? MOODS.Neutral
export const pct = (v) => (v == null ? '' : `${Math.round(v * 100)}%`)
