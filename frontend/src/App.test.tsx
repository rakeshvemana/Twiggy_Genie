import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import { requestUrl } from './test/helpers'
import type { Action, Cart, GenieEvent, Order, Pending, Step } from './types/shop'

const PROFILE = { diet: 'veg', allergens: ['peanut'], city: 'Pune', address: null, lat: null, lng: null, default_budget: 400 }
const ITEM = { dish_id: 'D1', name: 'Veg Noodles', quantity: 11, unit_price: 200, line_total: 2200, problems: [] }
const CART: Cart = {
  restaurant: { id: 'R1', name: 'Noodle House', accepting_orders: true },
  items: [ITEM],
  total: 2200,
  eta_minutes: 20,
  effective_budget: 400,
  over_budget: true,
}
const ORDER: Order = {
  order_id: 'o1',
  status: 'PLACED',
  restaurant_name: 'Noodle House',
  items: [ITEM],
  total: 2200,
  delivery_address: 'Pune',
  placed_at: '2026-12-23T10:00:00Z',
  estimated_delivery_at: '2026-12-23T10:20:00Z',
  can_cancel: true,
}
const waitingFor = (step: Step): Pending => ({
  preview: {
    preview_id: 'p1',
    restaurant_name: 'Noodle House',
    items: [ITEM],
    total: 2200,
    delivery_address: 'Pune',
    eta_minutes: 20,
    effective_budget: 400,
  },
  steps: ['budget_override', 'order', 'high_value'],
  next_step: step,
})

const events = (...list: unknown[]) => new Response(list.map((event) => `data: ${JSON.stringify(event)}\n\n`).join(''))

interface Call {
  method: string
  path: string
  body: unknown
}

/** A backend whose Genie answers each action with the next scripted list of events. */
function fakeBackend(replies: GenieEvent[][], overrides: Record<string, () => Response> = {}) {
  const calls: Call[] = []
  const state = { orders: [] as Order[] }
  const fetchFake = vi.fn<typeof fetch>((input, init) => {
    const path = new URL(requestUrl(input)).pathname.replace('/api/v1', '')
    const method = init?.method ?? 'GET'
    calls.push({ method, path, body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined })
    const name = path.replace(/^\/genie\/.*/, '/genie')
    const routes: Record<string, () => Response> = {
      'POST /auth/signup': () => Response.json({ token: 'token-1' }, { status: 201 }),
      'GET /me': () => Response.json({ id: 'u1', email: 'a@b.co', profile: PROFILE }),
      'GET /cart': () => Response.json(CART),
      'PUT /cart/items/D1': () => Response.json({ ...CART, items: [{ ...ITEM, quantity: 12 }] }),
      'GET /order-events': () => events({ orders: state.orders }),
      'GET /genie': () => Response.json({ items: [], pending: null }),
      'POST /genie': () => events(...(replies.shift() ?? []), { type: 'done' }),
      ...overrides,
    }
    const route = routes[`${method} ${name}`]
    return route ? Promise.resolve(route()) : Promise.reject(new TypeError('Failed to fetch'))
  })
  vi.stubGlobal('fetch', fetchFake)
  const actions = () => calls.filter((c) => c.method === 'POST' && c.path.startsWith('/genie')).map((c) => c.body as Action)
  return { calls, state, actions }
}

const signedIn = () => {
  localStorage.setItem('twiggy.token', 'token-1')
}

beforeEach(() => {
  localStorage.clear()
  Element.prototype.scrollIntoView = vi.fn()
})

describe('App', () => {
  it('signs up with the profile and opens the chat', async () => {
    const backend = fakeBackend([])
    const user = userEvent.setup()
    render(<App />)
    await user.type(screen.getByLabelText(/^Email/), 'a@b.co')
    await user.type(screen.getByLabelText(/^Password/), 'longpassword')
    await user.selectOptions(screen.getByLabelText('I eat'), 'Jain')
    await user.click(screen.getByLabelText('Peanut'))
    await user.type(screen.getByLabelText(/^Usual budget/), '400')
    await user.click(screen.getByRole('button', { name: 'Create account' }))

    expect(await screen.findByText('What would you like to eat?')).toBeInTheDocument()
    expect(backend.calls.find((call) => call.path === '/auth/signup')?.body).toMatchObject({
      email: 'a@b.co',
      profile: { diet: 'jain', allergens: ['peanut'], city: 'Bengaluru', default_budget: 400 },
    })
  })

  it('asks for each decision separately, then shows the order', async () => {
    signedIn()
    const backend = fakeBackend([
      [
        { type: 'tool', label: 'Prepared the order preview', state: 'done' },
        { type: 'text', text: 'Shall I place it?' },
        { type: 'preview', pending: waitingFor('budget_override') },
      ],
      [{ type: 'preview', pending: waitingFor('order') }],
      [{ type: 'preview', pending: waitingFor('high_value') }],
      [
        { type: 'text', text: 'Your order is placed.' },
        { type: 'order', order_id: 'o1' },
        { type: 'preview', pending: null },
      ],
    ])
    const user = userEvent.setup()
    render(<App />)
    await user.type(await screen.findByLabelText('Message to Genie'), 'noodles for the office')
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Send' })).toBeEnabled()
    })
    await user.click(screen.getByRole('button', { name: 'Send' }))

    await user.click(await screen.findByRole('button', { name: 'Allow ₹2,200' }))
    await user.click(await screen.findByRole('button', { name: 'Place order for ₹2,200' }))
    backend.state.orders = [ORDER]
    await user.click(await screen.findByRole('button', { name: 'Confirm ₹2,200' }))

    const log = screen.getByRole('log')
    expect(await within(log).findByText('Your order is placed.')).toBeInTheDocument()
    expect(await within(log).findByText('Order placed')).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Order preview' })).not.toBeInTheDocument()
    const approve = (kind: Step) => ({ type: 'approve', preview_id: 'p1', kind })
    expect(backend.actions()).toEqual([
      { type: 'message', text: 'noodles for the office' },
      approve('budget_override'),
      approve('order'),
      approve('high_value'),
    ])
  })

  it('restores a waiting order after a reload and can dismiss it', async () => {
    signedIn()
    const backend = fakeBackend([[{ type: 'preview', pending: null }]], {
      'GET /genie': () =>
        Response.json({
          items: [{ kind: 'user', text: 'noodles', state: null, order_id: null }],
          pending: waitingFor('order'),
        }),
    })
    render(<App />)
    await userEvent.click(await screen.findByRole('button', { name: 'Not now' }))
    await waitFor(() => {
      expect(screen.queryByRole('region', { name: 'Order preview' })).not.toBeInTheDocument()
    })
    expect(backend.actions()).toEqual([{ type: 'dismiss' }])
  })

  it('changes the cart without Genie', async () => {
    signedIn()
    const backend = fakeBackend([])
    render(<App />)
    await userEvent.click(await screen.findByRole('button', { name: 'One more Veg Noodles' }))
    expect(await screen.findByText('12')).toBeInTheDocument()
    expect(backend.calls.at(-1)).toEqual({ method: 'PUT', path: '/cart/items/D1', body: { quantity: 12 } })
  })

  it('says so when the server has no language model', async () => {
    signedIn()
    fakeBackend([], {
      'GET /genie': () => Response.json({ error: { code: 'genie_unavailable', message: 'x' } }, { status: 503 }),
    })
    render(<App />)
    expect(await screen.findByText(/Genie is not set up on this server/)).toBeInTheDocument()
    expect(await screen.findByText('Noodle House')).toBeInTheDocument()
  })

  it('returns to the start when the session has expired', async () => {
    signedIn()
    fakeBackend([], {
      'GET /me': () => Response.json({ error: { code: 'unauthorized', message: 'x' } }, { status: 401 }),
    })
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Create your account' })).toBeInTheDocument()
    expect(localStorage.getItem('twiggy.token')).toBeNull()
  })
})
