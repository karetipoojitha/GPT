import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '../api/client'

export const MAX_SECONDS = 120 // recording stops by itself after 2 minutes
const SPEECH_LEVEL = 0.02 // loudness (RMS, 0–1) above a quiet room's background noise
const SPEECH_SAMPLES = 3 // ...for at least 3 checks (0.3 s) before we believe someone spoke

// Whisper "hears" words like "Thank you." in silence, and Groq doesn't report how sure it
// is that there was speech. So the browser measures the microphone's loudness while
// recording, and a recording with no speech is never sent.
function listenForSpeech(stream) {
  const AudioCtx = window.AudioContext || window.webkitAudioContext
  if (!AudioCtx) return { heard: () => true, close() {} } // can't measure: let the backend decide
  const context = new AudioCtx()
  const analyser = context.createAnalyser()
  analyser.fftSize = 2048
  context.createMediaStreamSource(stream).connect(analyser)
  const samples = new Float32Array(analyser.fftSize)
  let loud = 0
  const timer = setInterval(() => {
    analyser.getFloatTimeDomainData(samples)
    let sum = 0
    for (const x of samples) sum += x * x
    if (Math.sqrt(sum / samples.length) > SPEECH_LEVEL) loud += 1
  }, 100)
  return {
    heard: () => loud >= SPEECH_SAMPLES,
    close() {
      clearInterval(timer)
      context.close()
    },
  }
}

// Records from the microphone with the browser's MediaRecorder, then sends the recording
// to the backend to be turned into text. onText(text) receives the words.
//   state: 'idle' | 'recording' | 'transcribing'
export function useVoiceRecorder(onText) {
  const [state, setState] = useState('idle')
  const [seconds, setSeconds] = useState(0)
  const [error, setError] = useState(null)
  const recorder = useRef(null)
  const cancelled = useRef(false)
  const onTextRef = useRef(onText)
  onTextRef.current = onText

  const supported = typeof window !== 'undefined' && !!navigator.mediaDevices?.getUserMedia && !!window.MediaRecorder

  const start = useCallback(async () => {
    setError(null)
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
    } catch (err) {
      setError(
        err?.name === 'NotAllowedError'
          ? 'Microphone access was blocked. Allow it in the browser (the icon in the address bar) and try again.'
          : 'No microphone was found.',
      )
      return
    }
    const chunks = []
    const ears = listenForSpeech(stream)
    const rec = new MediaRecorder(stream)
    cancelled.current = false
    rec.ondataavailable = (e) => e.data.size && chunks.push(e.data)
    rec.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop()) // turns the browser's "recording" dot off
      ears.close()
      recorder.current = null
      if (cancelled.current || !chunks.length) {
        setState('idle')
        return
      }
      if (!ears.heard()) {
        setError("I didn't hear anything. Check that the microphone isn't muted (or that the right one is selected) and try again.")
        setState('idle')
        return
      }
      setState('transcribing')
      try {
        const { text } = await api.transcribe(new Blob(chunks, { type: rec.mimeType || 'audio/webm' }))
        onTextRef.current(text)
      } catch (err) {
        setError(err.message)
      } finally {
        setState('idle')
      }
    }
    recorder.current = rec
    rec.start()
    setSeconds(0)
    setState('recording')
  }, [])

  const stop = useCallback(() => recorder.current?.state === 'recording' && recorder.current.stop(), [])
  const cancel = useCallback(() => {
    cancelled.current = true
    stop()
  }, [stop])

  // A clock while recording, stopping at the limit.
  useEffect(() => {
    if (state !== 'recording') return
    const timer = setInterval(() => setSeconds((s) => s + 1), 1000)
    return () => clearInterval(timer)
  }, [state])
  useEffect(() => {
    if (state === 'recording' && seconds >= MAX_SECONDS) stop()
  }, [state, seconds, stop])

  // Leaving the page (or the component) mid-recording throws the recording away.
  useEffect(() => () => {
    cancelled.current = true
    recorder.current?.state === 'recording' && recorder.current.stop()
  }, [])

  return { supported, state, seconds, error, start, stop, cancel, clearError: () => setError(null) }
}
