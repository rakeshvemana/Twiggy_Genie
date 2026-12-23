import { rupees } from './format'
import type { Chat } from './chat'

/** What Genie says aloud after a turn: its replies since the user last spoke, then the order. */
export function spokenReply({ items, pending }: Chat): string {
  const last = items.findLastIndex((item) => item.kind === 'user')
  const replies = items.slice(last + 1).flatMap((item) => (item.kind === 'genie' ? [item.text] : []))
  if (!pending) return replies.join(' ')
  const { items: dishes, restaurant_name, total, eta_minutes } = pending.preview
  const list = dishes.map((dish) => `${dish.quantity} ${dish.name}`).join(', ')
  const order = `${list}, from ${restaurant_name}. ${rupees(total)}, in about ${eta_minutes} minutes.`
  const question = {
    budget_override: `That is over your budget. Say yes to allow ${rupees(total)}.`,
    order: 'Say yes to place the order.',
    high_value: `This is a large order. Say yes again to confirm ${rupees(total)}.`,
  }[pending.next_step]
  return [...replies.filter((text) => !text.startsWith('Here is your order')), order, question].join(' ')
}

/** The browser's speech recognition. TypeScript's DOM types do not include it. */
export interface Recognition {
  lang: string
  interimResults: boolean
  onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void) | null
  onerror: ((event: { error: string }) => void) | null
  onend: (() => void) | null
  start: () => void
  abort: () => void
}

/** Undefined in browsers without speech recognition, such as Firefox. */
export function recognitionClass(): (new () => Recognition) | undefined {
  const names = window as { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition }
  return names.SpeechRecognition ?? names.webkitSpeechRecognition
}

export function hush(): void {
  if ('speechSynthesis' in window) window.speechSynthesis.cancel()
}

export function speak(text: string): void {
  if (!('speechSynthesis' in window) || !text) return
  hush()
  const utterance = new SpeechSynthesisUtterance(text)
  utterance.lang = 'en-IN'
  window.speechSynthesis.speak(utterance)
}
