import { useEffect, useRef, useState, type SyntheticEvent } from 'react'
import type { useGenie } from '../hooks/useGenie'
import { useVoice } from '../hooks/useVoice'
import type { ChatItem } from '../lib/chat'
import { ideasFor, weatherLine } from '../lib/ideas'
import { dishesIn } from '../lib/photos'
import { hush, speak, spokenReply } from '../lib/speech'
import type { Shop } from '../services/shop'
import type { Weather } from '../services/weather'
import type { Order } from '../types/shop'
import { DishPhoto } from './DishPhoto'
import { Icon } from './Icon'
import { LogoMark } from './Logo'
import { OrderCard } from './OrderCard'
import { PreviewCard } from './PreviewCard'
import { Button, ErrorNote, WakingNote } from './ui'
import { Welcome } from './Welcome'

const MOST_PHOTOS = 4

/** Photos of the dishes that a reply names. */
function MentionedDishes({ text }: { text: string }) {
  const dishes = dishesIn(text).slice(0, MOST_PHOTOS)
  if (dishes.length === 0) return null
  return (
    <ul className="mt-2 flex gap-2 overflow-x-auto pb-1" aria-hidden="true">
      {dishes.map((dish) => (
        <li key={dish} className="w-28 shrink-0 text-xs font-medium text-stone-700 capitalize">
          <DishPhoto name={dish} className="mb-1 h-22 w-28 rounded-2xl" />
          {dish}
        </li>
      ))}
    </ul>
  )
}

function Thinking() {
  return (
    <p className="flex items-center gap-2.5 text-sm text-stone-600">
      <LogoMark className="size-8" />
      <span className="flex gap-1" aria-hidden="true">
        {[0, 0.15, 0.3].map((delay) => (
          <span key={delay} className="size-2 animate-dot rounded-full bg-leaf-600" style={{ animationDelay: `${delay}s` }} />
        ))}
      </span>
      Genie is thinking…
    </p>
  )
}

function ToolLine({ text, state }: { text: string; state: 'running' | 'done' | 'refused' }) {
  const mark = { running: '…', done: '✓', refused: '!' }[state]
  const label = { running: 'Working', done: 'Done', refused: 'Refused' }[state]
  return (
    <p className="flex gap-2 pl-11 text-sm text-stone-600" data-state={state}>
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
        <p className="ml-auto w-fit max-w-[85%] animate-rise rounded-3xl rounded-br-lg bg-leaf-700 px-4 py-2.5 whitespace-pre-wrap text-white">
          {item.text}
        </p>
      )
    case 'genie':
      return (
        <div className="flex max-w-[92%] animate-rise items-start gap-2.5">
          <LogoMark className="mt-1 size-8" />
          <div className="min-w-0">
            <p className="w-fit rounded-3xl rounded-tl-lg bg-white px-4 py-2.5 whitespace-pre-wrap text-stone-900 shadow-sm">
              {item.text}
            </p>
            <MentionedDishes text={item.text} />
          </div>
        </div>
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

  const started = items.length > 0
  useEffect(() => {
    if (started || pending || error) end.current?.scrollIntoView({ block: 'end' })
  }, [started, items, pending, error, orderCount])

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
        <div role="log" aria-label="Conversation" aria-busy={phase === 'busy'} className="mx-auto max-w-3xl space-y-3">
          {items.length === 0 && phase !== 'loading' && (
            <Welcome ideas={ideas} outside={outside} disabled={!ready} onSay={say} />
          )}
          {phase === 'loading' && <WakingNote />}
          {items.map((item, index) => (
            <Item key={index} item={item} {...tracking} />
          ))}
          {phase === 'busy' && items.at(-1)?.kind === 'user' && (
            <Thinking />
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

      <form onSubmit={submit} className="px-3 pb-3 sm:px-6 sm:pb-5">
        <div className="mx-auto flex max-w-3xl items-center gap-1.5 rounded-full bg-white p-1.5 shadow-lg ring-1 ring-stone-200 focus-within:ring-2 focus-within:ring-leaf-700">
          <input
            className="min-w-0 flex-1 rounded-full bg-transparent px-4 py-2.5 text-base text-stone-900 outline-none placeholder:text-stone-500"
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
              look="quiet"
              className="size-11 px-0"
              aria-label={voice.listening ? 'Stop listening' : 'Speak to Genie'}
              aria-pressed={voice.listening}
              disabled={!ready}
              onClick={voice.listening ? voice.stop : voice.start}
            >
              <Icon name="mic" className={`size-5 ${voice.listening ? 'animate-pulse text-red-700' : ''}`} />
            </Button>
          )}
          <Button type="submit" look="call" className="size-11 px-0" aria-label="Send" disabled={!ready || !draft.trim()}>
            <Icon name="send" />
          </Button>
        </div>
      </form>
    </div>
  )
}
