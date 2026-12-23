import { describe, expect, it } from 'vitest'
import { HEALTH, INFO, NOT_READY, READY, json, requestUrl, routedFetch } from '../test/helpers'
import { ApiError, createApiClient } from './api'

const BASE = 'https://api.test'

describe('createApiClient', () => {
  it('requests the documented paths under the base URL', async () => {
    const fetchImpl = routedFetch({
      '/health': () => json(HEALTH),
      '/ready': () => json(READY),
      '/api/v1/info': () => json(INFO),
    })
    const client = createApiClient(BASE, { fetchImpl })
    await client.getHealth()
    await client.getReady()
    await client.getInfo()
    expect(fetchImpl.mock.calls.map(([url]) => requestUrl(url))).toEqual([
      `${BASE}/health`,
      `${BASE}/ready`,
      `${BASE}/api/v1/info`,
    ])
  })

  it('maps ready/503 to "unavailable" rather than throwing', async () => {
    const client = createApiClient(BASE, { fetchImpl: routedFetch({ '/ready': () => json(NOT_READY, 503) }) })
    await expect(client.getReady()).resolves.toBe('unavailable')
  })

  it('maps ready/200 to "connected"', async () => {
    const client = createApiClient(BASE, { fetchImpl: routedFetch({ '/ready': () => json(READY) }) })
    await expect(client.getReady()).resolves.toBe('connected')
  })

  it('does not trust a 200 that lacks the expected body', async () => {
    const client = createApiClient(BASE, { fetchImpl: routedFetch({ '/ready': () => json({ status: 'ok' }) }) })
    await expect(client.getReady()).rejects.toMatchObject({ kind: 'invalid-response' })
  })

  it('reports non-JSON and wrong-shape responses as invalid', async () => {
    const html = () => new Response('<html>proxy error</html>', { status: 200 })
    const client = createApiClient(BASE, {
      fetchImpl: routedFetch({ '/health': html, '/api/v1/info': () => json({ name: 1 }) }),
    })
    await expect(client.getHealth()).rejects.toMatchObject({ kind: 'invalid-response' })
    await expect(client.getInfo()).rejects.toMatchObject({ kind: 'invalid-response' })
  })

  it('reports unexpected HTTP statuses', async () => {
    const client = createApiClient(BASE, {
      fetchImpl: routedFetch({ '/health': () => json({}, 500), '/ready': () => json({}, 502) }),
    })
    await expect(client.getHealth()).rejects.toMatchObject({ kind: 'http', status: 500 })
    await expect(client.getReady()).rejects.toMatchObject({ kind: 'http', status: 502 })
  })

  it('turns network failures into a "network" ApiError', async () => {
    const client = createApiClient(BASE, {
      fetchImpl: routedFetch({ '/health': () => Promise.reject(new TypeError('Failed to fetch')) }),
    })
    const error = await client.getHealth().catch((e: unknown) => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ kind: 'network', message: 'Could not reach the backend' })
  })

  it('times out slow backends', async () => {
    const client = createApiClient(BASE, {
      timeoutMs: 30,
      fetchImpl: routedFetch({ '/health': () => new Promise<Response>(() => undefined) }),
    })
    await expect(client.getHealth()).rejects.toMatchObject({ kind: 'timeout' })
  })

  it('propagates caller cancellation instead of reporting it as a failure', async () => {
    const client = createApiClient(BASE, {
      fetchImpl: routedFetch({ '/health': () => new Promise<Response>(() => undefined) }),
    })
    const controller = new AbortController()
    const pending = client.getHealth(controller.signal)
    controller.abort()
    const error = await pending.catch((e: unknown) => e)
    expect(error).not.toBeInstanceOf(ApiError)
  })
})
