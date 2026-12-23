import type { Action, GenieEvent, Pending, SavedItem } from '../types/shop'

export type ChatItem =
  | { kind: 'user' | 'genie'; text: string }
  | { kind: 'tool'; text: string; state: 'running' | 'done' | 'refused' }
  | { kind: 'order'; orderId: string }

export interface Chat {
  items: ChatItem[]
  pending: Pending | null
}

export function fromSaved(items: SavedItem[]): ChatItem[] {
  return items.flatMap((item): ChatItem[] => {
    if (item.kind === 'order') return item.order_id ? [{ kind: 'order', orderId: item.order_id }] : []
    if (item.kind === 'tool') return [{ kind: 'tool', text: item.text, state: item.state ?? 'done' }]
    return [{ kind: item.kind, text: item.text }]
  })
}

/** What the user's action looks like in the chat. Steps before the last one leave no message. */
export function saidBy(action: Action, pending: Pending | null): ChatItem[] {
  if (action.type === 'message') return [{ kind: 'user', text: action.text }]
  if (action.type === 'dismiss') return [{ kind: 'user', text: 'Not now.' }]
  return action.kind === pending?.steps.at(-1) ? [{ kind: 'user', text: 'Yes, place the order.' }] : []
}

/** The chat after one streamed event. */
export function applyEvent(chat: Chat, event: GenieEvent): Chat {
  const last = chat.items.at(-1)
  const add = (item: ChatItem): Chat => ({ ...chat, items: [...chat.items, item] })
  const replaceLast = (item: ChatItem): Chat => ({ ...chat, items: [...chat.items.slice(0, -1), item] })

  switch (event.type) {
    case 'text':
      if (last?.kind === 'genie' && !event.new) return replaceLast({ kind: 'genie', text: last.text + event.text })
      return add({ kind: 'genie', text: event.text })
    case 'tool': {
      const item: ChatItem = { kind: 'tool', text: event.label, state: event.state }
      return last?.kind === 'tool' && last.state === 'running' ? replaceLast(item) : add(item)
    }
    case 'order':
      return add({ kind: 'order', orderId: event.order_id })
    case 'preview':
      return { ...chat, pending: event.pending }
    default:
      return chat
  }
}
