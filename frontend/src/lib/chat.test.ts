import { describe, expect, it } from 'vitest'
import type { GenieEvent } from '../types/shop'
import { applyEvent, type Chat } from './chat'

const after = (...events: GenieEvent[]) =>
  events.reduce<Chat>(applyEvent, { items: [{ kind: 'user', text: 'hi' }], pending: null }).items.slice(1)

describe('applyEvent', () => {
  it('joins streamed text and starts a new message when asked or after a tool', () => {
    expect(
      after(
        { type: 'text', text: 'Hel' },
        { type: 'text', text: 'lo' },
        { type: 'text', text: 'Next', new: true },
        { type: 'tool', label: 'Searched', state: 'done' },
        { type: 'text', text: 'Found' },
      ),
    ).toEqual([
      { kind: 'genie', text: 'Hello' },
      { kind: 'genie', text: 'Next' },
      { kind: 'tool', text: 'Searched', state: 'done' },
      { kind: 'genie', text: 'Found' },
    ])
  })

  it('replaces a running tool line with its result', () => {
    expect(
      after(
        { type: 'tool', label: 'Searching', state: 'running' },
        { type: 'tool', label: 'Searched', state: 'done' },
        { type: 'tool', label: 'Adding', state: 'running' },
      ),
    ).toEqual([
      { kind: 'tool', text: 'Searched', state: 'done' },
      { kind: 'tool', text: 'Adding', state: 'running' },
    ])
  })
})
