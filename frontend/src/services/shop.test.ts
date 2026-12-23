import { describe, expect, it, vi } from 'vitest'
import { createShop, readEvents } from './shop'

function streamOf(...chunks: Uint8Array[]): Response {
  return new Response(
    new ReadableStream({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(chunk)
        controller.close()
      },
    }),
  )
}

describe('readEvents', () => {
  it('survives any split of the stream, even inside a character, and skips heartbeats', async () => {
    const bytes = new TextEncoder().encode('data: {"text":"₹300"}\n\n: still here\n\ndata: {"n":2}\n\n')
    const events = []
    for await (const event of readEvents(streamOf(...Array.from(bytes, (byte) => Uint8Array.of(byte))))) {
      events.push(event)
    }
    expect(events).toEqual([{ text: '₹300' }, { n: 2 }])
  })
})

describe('createShop', () => {
  const answer = (status: number, body: unknown) =>
    vi.stubGlobal('fetch', vi.fn<typeof fetch>(() => Promise.resolve(Response.json(body, { status }))))

  it('shows the message of the backend', async () => {
    answer(422, { error: { code: 'not_allowed', message: 'Kung Pao Chicken is not vegetarian' } })
    const shop = createShop({ baseUrl: 'https://api.test', token: 't' })
    await expect(shop.setQuantity('D1', 2)).rejects.toThrow('Kung Pao Chicken is not vegetarian')
  })

  it('signs out when the token is no longer accepted', async () => {
    answer(401, { error: { code: 'unauthorized', message: 'Token expired' } })
    const onSignedOut = vi.fn()
    await expect(createShop({ baseUrl: 'https://api.test', token: 't', onSignedOut }).cart()).rejects.toThrow()
    expect(onSignedOut).toHaveBeenCalledOnce()
  })
})
