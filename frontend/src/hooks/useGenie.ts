import { useCallback, useEffect, useRef, useState } from 'react'
import { applyEvent, fromSaved, saidBy, type Chat } from '../lib/chat'
import { readStored, store } from '../lib/storage'
import { ShopError, errorText, type Shop } from '../services/shop'
import type { Action, Cart } from '../types/shop'

const STORAGE_KEY = 'twiggy.conversation'
const EMPTY: Chat = { items: [], pending: null }

function currentConversation(): string {
  const id = readStored(STORAGE_KEY) ?? crypto.randomUUID()
  store(STORAGE_KEY, id)
  return id
}

export function forgetConversation(): void {
  store(STORAGE_KEY, null)
}

interface Callbacks {
  onCart: (cart: Cart) => void
  /** The turn is over, so the cart and the orders may have changed. */
  onSettled: () => void
}

/** One conversation with Genie: loads it, sends the user's actions and applies the streamed reply. */
export function useGenie(shop: Shop, { onCart, onSettled }: Callbacks) {
  const [id, setId] = useState(currentConversation)
  const [chat, setChat] = useState<Chat>(EMPTY)
  const [phase, setPhase] = useState<'loading' | 'ready' | 'busy' | 'unavailable'>('loading')
  const [error, setError] = useState<string | null>(null)
  // The conversation on screen. A reply that arrives for an older one is not shown.
  const shown = useRef(id)

  const load = useCallback(
    async (conversation: string) => {
      const saved = await shop.conversation(conversation)
      if (shown.current === conversation) setChat({ items: fromSaved(saved.items), pending: saved.pending })
    },
    [shop],
  )

  useEffect(() => {
    let active = true
    load(id)
      .then(() => {
        if (active) setPhase('ready')
      })
      .catch((reason: unknown) => {
        if (!active) return
        const unavailable = reason instanceof ShopError && reason.code === 'genie_unavailable'
        setPhase(unavailable ? 'unavailable' : 'ready')
        if (!unavailable) setError(errorText(reason))
      })
    return () => {
      active = false
    }
  }, [id, load])

  async function act(action: Action): Promise<void> {
    if (phase !== 'ready') return
    setPhase('busy')
    setError(null)
    setChat((now) => ({ ...now, items: [...now.items, ...saidBy(action, now.pending)] }))
    let finished = false
    try {
      for await (const event of shop.act(id, action)) {
        if (shown.current !== id) return
        if (event.type === 'cart') onCart(event.cart)
        else if (event.type === 'error') setError(event.message)
        else if (event.type === 'done') finished = true
        else setChat((now) => applyEvent(now, event))
      }
      // The connection dropped, but the turn went on at the server.
      if (!finished) await load(id)
    } catch (reason) {
      if (shown.current === id) setError(errorText(reason))
    } finally {
      if (shown.current === id) setPhase('ready')
      onSettled()
    }
  }

  function startOver(): void {
    forgetConversation()
    const next = currentConversation()
    shown.current = next
    setChat(EMPTY)
    setError(null)
    setPhase('loading')
    setId(next)
  }

  return { ...chat, phase, error, act, startOver }
}
