import { afterEach, describe, expect, it, vi } from 'vitest'
import { createShop, readEvents, tryDemo } from './shop'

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

describe('a sleeping backend', () => {
  afterEach(() => {
    vi.useRealTimers()
  })

  /** Refuses the first two requests, as the host does while the backend starts. */
  function wakingBackend(body: unknown) {
    vi.useFakeTimers()
    let refusals = 2
    const fetchFake = vi.fn<typeof fetch>(() =>
      refusals-- > 0 ? Promise.reject(new TypeError('Failed to fetch')) : Promise.resolve(Response.json(body)),
    )
    vi.stubGlobal('fetch', fetchFake)
    return () => fetchFake.mock.calls.map(([, init]) => init?.method)
  }

  it('is asked again until it answers', async () => {
    const methods = wakingBackend({ total: 0 })
    const cart = createShop({ baseUrl: 'https://api.test', token: 't' }).cart()
    await vi.advanceTimersByTimeAsync(6_000)
    await expect(cart).resolves.toEqual({ total: 0 })
    expect(methods()).toEqual(['GET', 'GET', 'GET'])
  })

  it('gets a new demo account only once', async () => {
    const methods = wakingBackend({ token: 't' })
    const token = tryDemo('https://api.test')
    await vi.advanceTimersByTimeAsync(6_000)
    await expect(token).resolves.toBe('t')
    expect(methods()).toEqual(['GET', 'GET', 'GET', 'POST'])
  })

  it('is never sent a change twice', async () => {
    const methods = wakingBackend({})
    await expect(createShop({ baseUrl: 'https://api.test', token: 't' }).addDish('D1')).rejects.toThrow('Could not reach')
    expect(methods()).toEqual(['POST'])
  })
})
