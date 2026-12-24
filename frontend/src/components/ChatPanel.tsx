import { useEffect, useRef, useState, type SyntheticEvent } from 'react'
import type { useGenie } from '../hooks/useGenie'
import { useVoice } from '../hooks/useVoice'
import type { ChatItem } from '../lib/chat'
import { ideasFor, weatherLine } from '../lib/ideas'
import { hush, speak, spokenReply } from '../lib/speech'
import type { Shop } from '../services/shop'
import type { Weather } from '../services/weather'
import type { Order } from '../types/shop'
import { OrderCard } from './OrderCard'
import { PreviewCard } from './PreviewCard'
import { Button, ErrorNote, WakingNote } from './ui'

function ToolLine({ text, state }: { text: string; state: 'running' | 'done' | 'refused' }) {
  const mark = { running: '…', done: '✓', refused: '!' }[state]
  const label = { running: 'Working', done: 'Done', refused: 'Refused' }[state]
  return (
    <p className="flex gap-2 pl-1 text-sm text-stone-500" data-state={state}>
      <span
        role="img"
        aria-label={label}
        className={`w-3 shrink-0 text-center font-bold ${state === 'refused' ? 'text-amber-700' : state === 'done' ? 'text-emerald-700' : 'animate-pulse'}`}
      >
        {mark}
      </span>
      {text}
    </p>
  )
}

interface Tracking {
  shop: Shop
  orders: Order[] | null
  onOrderChange: () => void
}

function Item({ item, shop, orders, onOrderChange }: { item: ChatItem } & Tracking) {
  switch (item.kind) {
    case 'user':
      return (
        <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-orange-700 px-4 py-2.5 whitespace-pre-wrap text-white">
          {item.text}
        </p>
      )
    case 'genie':
      return (
        <p className="w-fit max-w-[85%] rounded-2xl rounded-bl-md bg-stone-100 px-4 py-2.5 whitespace-pre-wrap text-stone-900">
          {item.text}
        </p>
      )
    case 'tool':
      return <ToolLine text={item.text} state={item.state} />
    case 'order': {
      const order = orders?.find((candidate) => candidate.order_id === item.orderId)
      return order ? <OrderCard shop={shop} order={order} onChange={onOrderChange} /> : null
    }
  }
}

interface ChatPanelProps extends Tracking {
  genie: ReturnType<typeof useGenie>
  weather: Weather | null
  city?: string
  guestName: (guest: number) => string
}

export function ChatPanel({ genie, weather, city, guestName, ...tracking }: ChatPanelProps) {
  const { items, pending, phase, error, act } = genie
  const [draft, setDraft] = useState('')
  const [hour] = useState(() => new Date().getHours())
  const ideas = ideasFor(hour, weather)
  const outside = weather && city ? weatherLine(weather, city) : null
  const end = useRef<HTMLDivElement>(null)
  const ready = phase === 'ready'
  const orderCount = tracking.orders?.length
  // A message that was spoken gets a spoken answer.
  const answerAloud = useRef(false)
  const voice = useVoice({
    onHearing: setDraft,
    onSaid: (text) => {
      if (say(text)) answerAloud.current = true
      else setDraft(text)
    },
  })

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [items, pending, error, orderCount])

  useEffect(() => {
    if (phase !== 'ready' || !answerAloud.current) return
    answerAloud.current = false
    speak(error ?? spokenReply({ items, pending }))
  }, [phase, items, pending, error])

  /** False when there is nothing to send or Genie is still answering. */
  function say(text: string): boolean {
    if (!ready || !text.trim()) return false
    voice.stop()
    hush()
    setDraft('')
    void act({ type: 'message', text: text.trim() })
    return true
  }

  function submit(event: SyntheticEvent): void {
    event.preventDefault()
    say(draft)
  }

  if (phase === 'unavailable') {
    return (
      <div className="p-6">
        <ErrorNote>Genie is not set up on this server yet. It needs a GEMINI_API_KEY.</ErrorNote>
        <p className="mt-3 text-sm text-stone-700">
          You can still choose dishes in the cart, order with friends and follow your orders.
        </p>
      </div>
    )
  }

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-5 sm:px-6">
        <div role="log" aria-label="Conversation" aria-busy={phase === 'busy'} className="mx-auto max-w-2xl space-y-3">
          {items.length === 0 && phase !== 'loading' && (
            <div className="py-8 text-center">
              <h1 className="text-2xl font-bold text-stone-900">What would you like to eat?</h1>
              <p className="mt-2 text-stone-600">I always show you the order before anything is placed.</p>
              {outside && <p className="mt-4 text-sm font-medium text-orange-800">{outside}</p>}
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {ideas.map((idea) => (
                  <Button
                    key={idea}
                    look="secondary"
                    disabled={!ready}
                    onClick={() => {
                      say(idea)
                    }}
                  >
                    {idea}
                  </Button>
                ))}
              </div>
            </div>
          )}
          {phase === 'loading' && <WakingNote />}
          {items.map((item, index) => (
            <Item key={index} item={item} {...tracking} />
          ))}
          {phase === 'busy' && items.at(-1)?.kind === 'user' && (
            <p className="animate-pulse pl-1 text-sm text-stone-500">Genie is thinking…</p>
          )}
          {pending && (
            <PreviewCard
              pending={pending}
              disabled={!ready}
              guestName={guestName}
              onApprove={(kind) => {
                void act({ type: 'approve', preview_id: pending.preview.preview_id, kind })
              }}
              onDismiss={() => {
                void act({ type: 'dismiss' })
              }}
            />
          )}
          {error && <ErrorNote>{error}</ErrorNote>}
          {voice.problem && <ErrorNote>{voice.problem}</ErrorNote>}
          <div ref={end} />
        </div>
      </div>

      <form onSubmit={submit} className="border-t border-stone-200 bg-white p-3 sm:px-6">
        <div className="mx-auto flex max-w-2xl gap-2">
          <input
            className="min-w-0 flex-1 rounded-lg border border-stone-300 px-4 py-2.5 text-base text-stone-900 focus:border-orange-700 focus:outline-2 focus:outline-orange-700"
            aria-label="Message to Genie"
            placeholder={voice.listening ? 'Listening…' : pending ? 'Say yes, or ask for a change' : 'Tell Genie what you want'}
            maxLength={1000}
            autoComplete="off"
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value)
            }}
          />
          {voice.supported && (
            <Button
              look="secondary"
              aria-label={voice.listening ? 'Stop listening' : 'Speak to Genie'}
              aria-pressed={voice.listening}
              disabled={!ready}
              onClick={voice.listening ? voice.stop : voice.start}
            >
              <svg viewBox="0 0 24 24" className={`size-5 ${voice.listening ? 'animate-pulse text-red-700' : ''}`} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
                <rect x="9" y="3" width="6" height="11" rx="3" />
                <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
              </svg>
            </Button>
          )}
          <Button type="submit" disabled={!ready || !draft.trim()}>
            Send
          </Button>
        </div>
      </form>
    </div>
  )
}
