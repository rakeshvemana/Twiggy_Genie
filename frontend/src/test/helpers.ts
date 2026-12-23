import { vi } from 'vitest'

export const HEALTH = { status: 'healthy', service: 'twiggy-genie' }
export const READY = { status: 'ready', database: 'connected' }
export const NOT_READY = { status: 'not_ready', database: 'unavailable' }
export const INFO = { name: 'Twiggy Genie', version: '0.1.0', environment: 'development' }

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

/** The URL string of whatever was passed as fetch's first argument. */
export function requestUrl(input: Parameters<typeof fetch>[0]): string {
  return typeof input === 'string' ? input : input instanceof URL ? input.href : input.url
}

type Route = () => Response | Promise<Response>

/** A fetch fake that routes by URL path and records every requested URL. */
export function routedFetch(routes: Partial<Record<'/health' | '/ready' | '/api/v1/info', Route>>) {
  const fn = vi.fn<typeof fetch>((input, init) => {
    const url = new URL(requestUrl(input))
    const route = routes[url.pathname as keyof typeof routes]
    if (!route) return Promise.reject(new Error(`unrouted ${url.pathname}`))
    const signal = init?.signal
    return new Promise<Response>((resolve, reject) => {
      signal?.addEventListener('abort', () => {
        reject(signal.reason instanceof Error ? signal.reason : new DOMException('Aborted', 'AbortError'))
      })
      Promise.resolve()
        .then(route)
        .then(resolve, reject)
    })
  })
  return fn
}

export const allHealthy = () =>
  routedFetch({ '/health': () => json(HEALTH), '/ready': () => json(READY), '/api/v1/info': () => json(INFO) })

export const backendDown = () => {
  const refuse: Route = () => Promise.reject(new TypeError('Failed to fetch'))
  return routedFetch({ '/health': refuse, '/ready': refuse, '/api/v1/info': refuse })
}

/** Responses that never settle (until aborted): holds the UI in its loading state. */
export const neverResponds = () => {
  const hang: Route = () => new Promise<Response>(() => undefined)
  return routedFetch({ '/health': hang, '/ready': hang, '/api/v1/info': hang })
}
