import { useEffect, useRef, useState, type SyntheticEvent } from 'react'
import type { useGenie } from '../hooks/useGenie'
import type { ChatItem } from '../lib/chat'
import type { Shop } from '../services/shop'
import type { Order } from '../types/shop'
import { OrderCard } from './OrderCard'
import { PreviewCard } from './PreviewCard'
import { Button, ErrorNote } from './ui'

const IDEAS = ['Something spicy under ₹300, within 30 minutes', 'A light lunch', 'A dessert under ₹150', 'My usual']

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

export function ChatPanel({ genie, ...tracking }: { genie: ReturnType<typeof useGenie> } & Tracking) {
  const { items, pending, phase, error, act } = genie
  const [draft, setDraft] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const ready = phase === 'ready'
  const orderCount = tracking.orders?.length

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'end' })
  }, [items, pending, error, orderCount])

  function say(text: string): void {
    if (!ready || !text.trim()) return
    setDraft('')
    void act({ type: 'message', text: text.trim() })
  }

  function submit(event: SyntheticEvent): void {
    event.preventDefault()
    say(draft)
  }

  if (phase === 'unavailable') {
    return (
      <div className="p-6">
        <ErrorNote>Genie is not set up on this server yet. It needs a GEMINI_API_KEY.</ErrorNote>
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
              <div className="mt-6 flex flex-wrap justify-center gap-2">
                {IDEAS.map((idea) => (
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
              onApprove={(kind) => {
                void act({ type: 'approve', preview_id: pending.preview.preview_id, kind })
              }}
              onDismiss={() => {
                void act({ type: 'dismiss' })
              }}
            />
          )}
          {error && <ErrorNote>{error}</ErrorNote>}
          <div ref={end} />
        </div>
      </div>

      <form onSubmit={submit} className="border-t border-stone-200 bg-white p-3 sm:px-6">
        <div className="mx-auto flex max-w-2xl gap-2">
          <input
            className="min-w-0 flex-1 rounded-lg border border-stone-300 px-4 py-2.5 text-base text-stone-900 focus:border-orange-700 focus:outline-2 focus:outline-orange-700"
            aria-label="Message to Genie"
            placeholder={pending ? 'Say yes, or ask for a change' : 'Tell Genie what you want'}
            maxLength={1000}
            autoComplete="off"
            value={draft}
            onChange={(e) => {
              setDraft(e.target.value)
            }}
          />
          <Button type="submit" disabled={!ready || !draft.trim()}>
            Send
          </Button>
        </div>
      </form>
    </div>
  )
}
