import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import type { Recognition } from './lib/speech'
import { requestUrl } from './test/helpers'
import type { Action, Cart, GenieEvent, Order, Pending, Step } from './types/shop'

const PROFILE = { diet: 'veg', allergens: ['peanut'], city: 'Pune', address: null, lat: null, lng: null, default_budget: 400 }
const ITEM = { dish_id: 'D1', name: 'Veg Noodles', quantity: 11, unit_price: 200, line_total: 2200, guest: null, allergens: [], problems: [] }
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
  note: 'Demo: cooking and delivery run 5 times faster than in real life.',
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
      'GET /info': () => Response.json({ name: 'Twiggy Genie', version: '1', environment: 'test' }),
      'POST /auth/signup': () => Response.json({ token: 'token-1' }, { status: 201 }),
      'GET /me': () => Response.json({ id: 'u1', email: 'a@b.co', profile: PROFILE }),
      'GET /cart': () => Response.json(CART),
      'GET /cart/group': () => Response.json(null),
      'GET /restaurants': () => Response.json({ restaurants: [{ id: 'R1', name: 'Noodle House', cuisine: 'Chinese', rating: 4.2 }] }),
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

/** The browser's speech APIs, driven by the test. */
function fakeSpeech() {
  const made: Recognition[] = []
  const spoken: string[] = []
  class FakeRecognition implements Recognition {
    lang = ''
    interimResults = false
    onresult: Recognition['onresult'] = null
    onerror: Recognition['onerror'] = null
    onend: Recognition['onend'] = null
    start = vi.fn()
    abort = vi.fn()
    constructor() {
      made.push(this)
    }
  }
  vi.stubGlobal('webkitSpeechRecognition', FakeRecognition)
  vi.stubGlobal('SpeechSynthesisUtterance', class {
      text: string
      constructor(text: string) {
        this.text = text
      }
    })
  vi.stubGlobal('speechSynthesis', { cancel: vi.fn(), speak: (utterance: { text: string }) => spoken.push(utterance.text) })
  return {
    spoken,
    hear: (transcript: string, isFinal: boolean) => {
      act(() => made.at(-1)?.onresult?.({ results: [Object.assign([{ transcript }], { isFinal })] }))
    },
    fail: (error: string) => {
      act(() => {
        made.at(-1)?.onerror?.({ error })
        made.at(-1)?.onend?.()
      })
    },
  }
}

const GROUP = '0b7c1a52-6c1e-4d5f-9a3b-2f4e6d8c0a11'

const signedIn = () => {
  localStorage.setItem('twiggy.token', 'token-1')
}

beforeEach(() => {
  localStorage.clear()
  location.hash = ''
  Element.prototype.scrollIntoView = vi.fn()
})

describe('App', () => {
  it('signs up with the profile and opens the chat', async () => {
    const backend = fakeBackend([])
    const user = userEvent.setup()
    render(<App />)
    await user.type(screen.getByLabelText(/^Email/), 'a@b.co')
    await user.type(screen.getByLabelText(/^Password/), 'longpassword')
    expect(screen.getByLabelText('I eat')).toHaveDisplayValue('Non-veg (everything)')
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
    expect(within(log).getByText(/run 5 times faster than in real life/)).toBeInTheDocument()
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
    expect(await within(screen.getByRole('region', { name: 'Cart' })).findByText('12')).toBeInTheDocument()
    expect(backend.calls.at(-1)).toEqual({ method: 'PUT', path: '/cart/items/D1', body: { quantity: 12 } })
  })

  it('opens a demo without an account', async () => {
    const backend = fakeBackend([], { 'POST /api/eval/token': () => Response.json({ token: 'demo' }) })
    render(<App />)
    await userEvent.click(screen.getByRole('button', { name: 'Try it without an account' }))
    expect(await screen.findByText('What would you like to eat?')).toBeInTheDocument()
    expect(backend.calls.find((call) => call.path === '/api/eval/token')?.body).toMatchObject({ diet: 'veg', allergens: ['peanut'] })
  })

  it('orders without Genie, with the same three decisions', async () => {
    signedIn()
    const preview = {
      ...waitingFor('order').preview,
      confirmation_id: 'first',
      needs_budget_override: true,
      needs_high_value_confirmation: true,
    }
    const answers = [
      { status: 'confirmation_required', confirmation_id: 'second' },
      { status: 'placed', confirmation_id: null },
    ]
    const backend = fakeBackend([], {
      'POST /cart/preview': () => Response.json(preview),
      'POST /previews/p1/approvals': () => Response.json({}),
      'POST /orders': () => Response.json(answers.shift()),
    })
    const user = userEvent.setup()
    render(<App />)
    await user.click(await screen.findByRole('button', { name: 'Review order' }))
    await user.click(await screen.findByRole('button', { name: 'Allow ₹2,200' }))
    await user.click(await screen.findByRole('button', { name: 'Place order for ₹2,200' }))
    await user.click(await screen.findByRole('button', { name: 'Confirm ₹2,200' }))
    expect(await screen.findByRole('button', { name: 'Review order' })).toBeInTheDocument()
    expect(backend.calls.filter((call) => call.path === '/orders').map((call) => call.body)).toEqual([
      { confirmation_id: 'first' },
      { confirmation_id: 'second' },
    ])
  })

  it('shows the host what friends added, and warns about the host’s own allergens', async () => {
    signedIn()
    const chikki = { ...ITEM, dish_id: 'D2', name: 'Peanut Chikki', quantity: 2, guest: 1, allergens: ['peanut'] }
    fakeBackend([], {
      'GET /cart': () => Response.json({ ...CART, items: [ITEM, chikki] }),
      'GET /cart/group': () =>
        Response.json({
          id: GROUP, restaurant_id: 'R1', restaurant_name: 'Noodle House', locked: false,
          guests: [{ id: 'g1', number: 1, name: 'Asha', items: [chikki], total: 400 }],
        }),
    })
    render(<App />)
    expect(await screen.findByText(/2 for Asha/)).toHaveTextContent('Contains peanut, which you avoid')
    expect(screen.getByLabelText('Link for friends')).toHaveValue(`${location.origin}/#group=${GROUP}`)
    expect(screen.getByText('Owes ₹400')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'One more Peanut Chikki' })).not.toBeInTheDocument()
  })

  it('lets a friend join from the link and blocks unsafe dishes', async () => {
    location.hash = `#group=${GROUP}`
    const info = { restaurant_name: 'Noodle House', city: 'Pune', cuisine: 'Chinese', state: 'open', order_status: null }
    const view = { ...info, name: 'Asha', items: [], total: 0 }
    const dish = { id: 'D1', name: 'Veg Noodles', price: 200, spice_level: 2, allergens: [], allowed: true, problems: [] }
    const unsafe = { ...dish, id: 'D2', name: 'Peanut Chikki', allowed: false, problems: ['contains peanut'] }
    const backend = fakeBackend([], {
      [`GET /groups/${GROUP}`]: () => Response.json(info),
      [`POST /groups/${GROUP}/guests`]: () => Response.json({ guest_token: 'guest-1' }, { status: 201 }),
      [`GET /groups/${GROUP}/me`]: () => Response.json(view),
      [`GET /groups/${GROUP}/menu`]: () => Response.json({ dishes: [dish, unsafe] }),
      [`PUT /groups/${GROUP}/items/D1`]: () => Response.json({ ...view, items: [{ ...ITEM, quantity: 1 }], total: 200 }),
    })
    const user = userEvent.setup()
    render(<App />)
    await user.type(await screen.findByLabelText('Your name'), 'Asha')
    await user.click(screen.getByLabelText('Peanut'))
    await user.click(screen.getByRole('button', { name: 'Join and see the menu' }))
    expect(await screen.findByText('Not for you: contains peanut')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add Peanut Chikki' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Add Veg Noodles' }))
    expect(await screen.findByText('Asha, your dishes come to ₹200')).toBeInTheDocument()
    expect(backend.calls.find((call) => call.path.endsWith('/guests'))?.body).toEqual({
      name: 'Asha', diet: 'nonveg', allergens: ['peanut'],
    })
    expect(localStorage.getItem('twiggy.token')).toBeNull()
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

  it('orders by voice and reads the preview aloud', async () => {
    signedIn()
    const mic = fakeSpeech()
    const backend = fakeBackend([
      [
        { type: 'text', text: 'Veg Noodles is the best match.' },
        { type: 'preview', pending: waitingFor('order') },
      ],
      [{ type: 'text', text: 'Your order is placed.' }, { type: 'order', order_id: 'o1' }, { type: 'preview', pending: null }],
    ])
    const user = userEvent.setup()
    render(<App />)
    const button = await screen.findByRole('button', { name: 'Speak to Genie' })
    await waitFor(() => {
      expect(button).toBeEnabled()
    })
    await user.click(button)
    mic.hear('noodles for', false)
    expect(screen.getByLabelText('Message to Genie')).toHaveValue('noodles for')
    expect(backend.actions()).toEqual([])
    mic.hear('noodles for the office', true)
    await waitFor(() => {
      expect(mic.spoken).toEqual([
        'Veg Noodles is the best match. 11 Veg Noodles, from Noodle House. ₹2,200, in about 20 minutes. Say yes to place the order.',
      ])
    })
    await user.click(screen.getByRole('button', { name: 'Speak to Genie' }))
    mic.hear('Yes', true)
    await waitFor(() => {
      expect(mic.spoken[1]).toBe('Your order is placed.')
    })
    expect(backend.actions()).toEqual([
      { type: 'message', text: 'noodles for the office' },
      { type: 'message', text: 'Yes' },
    ])
  })

  it('explains a blocked microphone, and stays silent for typed messages', async () => {
    signedIn()
    const mic = fakeSpeech()
    fakeBackend([[{ type: 'text', text: 'Hello!' }]])
    const user = userEvent.setup()
    render(<App />)
    const button = await screen.findByRole('button', { name: 'Speak to Genie' })
    await waitFor(() => {
      expect(button).toBeEnabled()
    })
    await user.click(button)
    mic.fail('not-allowed')
    expect(await screen.findByText(/Allow the microphone/)).toBeInTheDocument()
    await user.type(screen.getByLabelText('Message to Genie'), 'hi{Enter}')
    expect(await screen.findByText('Hello!')).toBeInTheDocument()
    expect(mic.spoken).toEqual([])
  })

  it('has no microphone button without speech recognition', async () => {
    signedIn()
    fakeBackend([])
    render(<App />)
    await screen.findByLabelText('Message to Genie')
    expect(screen.queryByRole('button', { name: 'Speak to Genie' })).not.toBeInTheDocument()
  })

  it('shows a real order over MCP, and that a made-up confirmation id is refused', async () => {
    location.hash = '#connect'
    const asked: { name: string; arguments: Record<string, unknown> }[] = []
    const answers = [
      { structuredContent: { restaurants: [{ name: 'Noodle House', matching_dishes: [{ id: 'D1', name: 'Veg Noodles', price: 200, eta_minutes: 20 }] }] } },
      { structuredContent: { total: 200 } },
      { isError: true, content: [{ text: 'Error executing tool place_order: [invalid_confirmation] Preview the order first.' }] },
      { structuredContent: { total: 200, confirmation_id: 'c-1' } },
      { structuredContent: { status: 'placed' } },
    ]
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>((input, init) => {
        const path = new URL(requestUrl(input)).pathname
        if (path === '/api/eval/token') return Promise.resolve(Response.json({ token: 't' }))
        if (path !== '/mcp') return Promise.resolve(Response.json({}))
        asked.push((JSON.parse(init?.body as string) as { params: (typeof asked)[number] }).params)
        return Promise.resolve(Response.json({ result: answers.shift() }))
      }),
    )
    const user = userEvent.setup()
    render(<App />)
    await user.click(screen.getByRole('button', { name: /^Find something spicy/ }))
    expect(await screen.findByText(/Veg Noodles from Noodle House: ₹200/)).toBeInTheDocument()
    await user.click(await screen.findByRole('button', { name: 'Add it to the cart' }))
    await user.click(await screen.findByRole('button', { name: /^Try to cheat/ }))
    expect(await screen.findByText(/Preview the order first/)).toHaveTextContent('Refused by the server.')
    await user.click(await screen.findByRole('button', { name: 'Preview the order' }))
    await user.click(await screen.findByRole('button', { name: /^The user says yes/ }))
    expect(await screen.findByText('That was a complete order over MCP.')).toBeInTheDocument()
    expect(asked.at(1)).toEqual({ name: 'add_to_cart', arguments: { dish_id: 'D1', quantity: 1 } })
    expect(asked.at(-1)).toEqual({ name: 'place_order', arguments: { confirmation_id: 'c-1' } })
  })
})
