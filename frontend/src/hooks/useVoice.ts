import { useEffect, useRef, useState } from 'react'
import { hush, recognitionClass, type Recognition } from '../lib/speech'

const PROBLEMS: Record<string, string> = {
  'not-allowed': 'Allow the microphone in your browser to order by voice.',
  'audio-capture': 'No microphone was found.',
  'no-speech': 'I did not hear anything. Please try again.',
  network: 'Speech recognition is not reachable right now. Please type instead.',
}

interface Callbacks {
  /** The words so far, while the user is still speaking. */
  onHearing: (text: string) => void
  onSaid: (text: string) => void
}

/** Listens for one sentence at a time, only after the user presses the microphone. */
export function useVoice({ onHearing, onSaid }: Callbacks) {
  const [listening, setListening] = useState(false)
  const [problem, setProblem] = useState<string | null>(null)
  const active = useRef<Recognition | null>(null)

  function stop(): void {
    const recognition = active.current
    active.current = null
    setListening(false)
    recognition?.abort()
  }

  useEffect(
    () => () => {
      active.current?.abort()
      active.current = null
      hush()
    },
    [],
  )

  function start(): void {
    const SpeechRecognition = recognitionClass()
    if (!SpeechRecognition || active.current) return
    hush() // or the microphone would hear Genie
    const recognition = new SpeechRecognition()
    active.current = recognition
    recognition.lang = 'en-IN'
    recognition.interimResults = true
    recognition.onresult = ({ results }) => {
      if (active.current !== recognition) return
      const heard = Array.from(results)
      const text = heard.map((result) => result[0]?.transcript ?? '').join('')
      if (heard.at(-1)?.isFinal) {
        stop()
        onSaid(text)
      } else onHearing(text)
    }
    recognition.onerror = ({ error }) => {
      if (active.current === recognition) setProblem(PROBLEMS[error] ?? 'I could not hear that. Please try again.')
    }
    recognition.onend = () => {
      if (active.current !== recognition) return
      active.current = null
      setListening(false)
    }
    setProblem(null)
    setListening(true)
    recognition.start()
  }

  return { supported: recognitionClass() !== undefined, listening, problem, start, stop }
}
