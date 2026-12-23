import type { Account, Action, Cart, Conversation, GenieEvent, Order, Profile } from '../types/shop'

/** An error the user can read: the backend's own message, or why it could not be reached. */
export class ShopError extends Error {
  readonly code: string

  constructor(code: string, message: string) {
    super(message)
    this.name = 'ShopError'
    this.code = code
  }
}

export function errorText(error: unknown): string {
  return error instanceof ShopError ? error.message : 'Something went wrong. Please try again.'
}

interface Options {
  baseUrl: string
  token?: string
  /** Called when the backend no longer accepts the token. */
  onSignedOut?: () => void
}

/** A sleeping free-tier backend can need about a minute to answer the first request. */
const TIMEOUT_MS = 75_000

async function send(
  { baseUrl, token, onSignedOut }: Options,
  method: string,
  path: string,
  body?: unknown,
  signal: AbortSignal = AbortSignal.timeout(TIMEOUT_MS),
): Promise<Response> {
  const headers: Record<string, string> = {}
  if (token) headers.Authorization = `Bearer ${token}`
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  let response: Response
  try {
    response = await fetch(`${baseUrl}/api/v1${path}`, {
      method,
      headers,
      signal,
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    })
  } catch {
    throw new ShopError('network', 'Could not reach the server. Check your connection and try again.')
  }
  if (response.ok) return response
  if (response.status === 401 && token) onSignedOut?.()
  throw await readError(response)
}

async function readError(response: Response): Promise<ShopError> {
  try {
    const { error } = (await response.json()) as {
      error: { code: string; message: string; details?: { field?: string; message?: string }[] }
    }
    const detail = error.details?.[0]?.message
    return new ShopError(error.code, detail ? `${error.message}: ${detail}` : error.message)
  } catch {
    return new ShopError('http', `The server answered with an error (${response.status}).`)
  }
}

/** Reads server-sent events whose data is one JSON object each. Comment lines are ignored. */
export async function* readEvents(response: Response): AsyncGenerator {
  if (!response.body) return
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    for (;;) {
      const { done, value } = await reader.read()
      if (done) return
      buffer += decoder.decode(value, { stream: true })
      const blocks = buffer.split('\n\n')
      buffer = blocks.pop() ?? ''
      for (const block of blocks) {
        if (block.startsWith('data: ')) yield JSON.parse(block.slice(6))
      }
    }
  } finally {
    await reader.cancel().catch(() => undefined)
  }
}

export async function signUp(baseUrl: string, email: string, password: string, profile: Profile): Promise<string> {
  const response = await send({ baseUrl }, 'POST', '/auth/signup', { email, password, profile })
  return ((await response.json()) as { token: string }).token
}

export async function logIn(baseUrl: string, email: string, password: string): Promise<string> {
  const response = await send({ baseUrl }, 'POST', '/auth/login', { email, password })
  return ((await response.json()) as { token: string }).token
}

/** Everything a signed-in user can do. */
export function createShop(options: Options) {
  async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
    return (await (await send(options, method, path, body)).json()) as T
  }

  return {
    account: () => call<Account>('GET', '/me'),
    saveProfile: (profile: Profile) => call<Account>('PUT', '/me/profile', profile),

    cart: () => call<Cart>('GET', '/cart'),
    setQuantity: (dishId: string, quantity: number) => call<Cart>('PUT', `/cart/items/${dishId}`, { quantity }),
    removeDish: (dishId: string) => call<Cart>('DELETE', `/cart/items/${dishId}`),
    clearCart: () => call<Cart>('DELETE', '/cart'),
    setOrderLimit: (amount: number | null) => call<Cart>('PUT', '/cart/budget', { amount }),

    cancelOrder: (orderId: string) => call<Order>('POST', `/orders/${orderId}/cancel`),
    /** The recent orders now and after every change, until none of them is on its way. */
    async *followOrders(signal: AbortSignal): AsyncGenerator<{ orders: Order[] }> {
      const response = await send(options, 'GET', '/order-events', undefined, signal)
      yield* readEvents(response) as AsyncGenerator<{ orders: Order[] }>
    },

    conversation: (id: string) => call<Conversation>('GET', `/genie/conversations/${id}`),
    async *act(id: string, action: Action): AsyncGenerator<GenieEvent> {
      const signal = AbortSignal.timeout(180_000)
      const response = await send(options, 'POST', `/genie/conversations/${id}`, action, signal)
      yield* readEvents(response) as AsyncGenerator<GenieEvent>
    },
  }
}

export type Shop = ReturnType<typeof createShop>
