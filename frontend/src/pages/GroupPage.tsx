import { useCallback, useEffect, useMemo, useState, type SyntheticEvent } from 'react'
import { DishMenu } from '../components/DishMenu'
import { Logo } from '../components/Logo'
import { EatingFields } from '../components/ProfileFields'
import { Button, ErrorNote, Field, inputClass } from '../components/ui'
import { rupees } from '../lib/format'
import { readStored, store } from '../lib/storage'
import { createGuest, errorText, ShopError } from '../services/shop'
import { STATUS_TEXT, type Allergen, type Diet, type GroupInfo, type GuestView, type MenuDish } from '../types/shop'

const POLL_MS = 5000
const MAX_QUANTITY = 10

const CLOSED = {
  locked: 'The host has stopped changes.',
  expired: 'This link has expired. Ask the host for a new one.',
}

interface GroupPageProps {
  baseUrl: string
  groupId: string
}

/** What a friend sees after opening the shared link. No account is needed. */
export function GroupPage({ baseUrl, groupId }: GroupPageProps) {
  const key = `twiggy.guest.${groupId}`
  const [token, setToken] = useState(() => readStored(key))
  const guest = useMemo(() => createGuest(baseUrl, groupId, token ?? undefined), [baseUrl, groupId, token])
  const [info, setInfo] = useState<GroupInfo | null>(null)
  const [view, setView] = useState<GuestView | null>(null)
  const [dishes, setDishes] = useState<MenuDish[] | null>(null)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const forget = useCallback(() => {
    store(key, null)
    setToken(null)
    setView(null)
    setDishes(null)
  }, [key])

  const fail = useCallback(
    (reason: unknown) => {
      if (reason instanceof ShopError && reason.code === 'not_a_guest') forget()
      setError(errorText(reason))
    },
    [forget],
  )

  useEffect(() => {
    let active = true
    const refresh = () => {
      if (document.hidden) return
      const load = token
        ? guest.view().then((latest) => {
            if (active) setView(latest)
            return latest
          })
        : guest.info()
      load.then(
        (latest) => {
          if (active) setInfo(latest)
        },
        (reason: unknown) => {
          if (active) fail(reason)
        },
      )
    }
    refresh()
    const timer = setInterval(refresh, POLL_MS)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [guest, token, fail])

  useEffect(() => {
    if (token) guest.menu().then((menu) => { setDishes(menu.dishes) }, fail)
  }, [guest, token, fail])

  async function change(dish: MenuDish, quantity: number): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      setView(await guest.setQuantity(dish.id, quantity))
    } catch (reason) {
      fail(reason)
    }
    setWorking(false)
  }

  const chosen = Object.fromEntries((view?.items ?? []).map((item) => [item.dish_id, item.quantity]))
  const state = info?.state

  return (
    <div className="min-h-dvh bg-page text-stone-800">
      <header className="bg-leaf-900 px-5 pt-6 pb-8 text-white">
        <div className="mx-auto max-w-3xl">
          <Logo />
          {info && (
            <>
              <h1 className="mt-6 text-3xl font-extrabold tracking-tight sm:text-4xl">Group order from {info.restaurant_name}</h1>
              <p className="mt-2 text-leaf-100">
                {info.cuisine}, {info.city}. The host reviews and pays for everything.
              </p>
            </>
          )}
        </div>
      </header>
      <main className="mx-auto max-w-3xl px-5 pb-32">
        {!info && !error && <p className="mt-6 text-stone-600">Opening the group order…</p>}
        <div className="mt-5 space-y-5">
          {error && <ErrorNote>{error}</ErrorNote>}
          {state === 'ordered' && (
            <p role="status" className="rounded-xl bg-emerald-50 px-4 py-3 font-medium text-emerald-900">
              The host has ordered{info?.order_status ? `. Status: ${STATUS_TEXT[info.order_status].toLowerCase()}.` : '.'}
            </p>
          )}
          {(state === 'locked' || state === 'expired') && (
            <p role="status" className="rounded-xl bg-amber-50 px-4 py-3 text-amber-900">
              {CLOSED[state]}
            </p>
          )}
          {info && !token && state === 'open' && (
            <JoinForm
              join={async (name, diet, allergens) => {
                const issued = await guest.join(name, diet, allergens)
                store(key, issued)
                setError(null)
                setToken(issued)
              }}
            />
          )}
          {state === 'ordered' && view && view.items.length > 0 && (
            <ul className="space-y-1 text-sm">
              {view.items.map((item) => (
                <li key={item.dish_id} className="flex justify-between">
                  <span>
                    {item.quantity} × {item.name}
                  </span>
                  <span className="tabular-nums">{rupees(item.line_total)}</span>
                </li>
              ))}
            </ul>
          )}
          {token && dishes && state !== 'ordered' && (
            <DishMenu
              dishes={dishes}
              chosen={chosen}
              max={MAX_QUANTITY}
              disabled={working || state !== 'open'}
              onQuantity={(dish, quantity) => {
                void change(dish, quantity)
              }}
            />
          )}
        </div>
      </main>
      {view && (
        <p
          role="status"
          className="fixed inset-x-0 bottom-0 bg-leaf-900 px-5 py-4 text-center font-semibold text-white"
        >
          {view.items.length === 0
            ? `Hi ${view.name}, add what you would like.`
            : `${view.name}, your dishes come to ${rupees(view.total)}`}
        </p>
      )}
    </div>
  )
}

function JoinForm({ join }: { join: (name: string, diet: Diet, allergens: Allergen[]) => Promise<void> }) {
  const [name, setName] = useState('')
  const [diet, setDiet] = useState<Diet>('nonveg')
  const [allergens, setAllergens] = useState<Allergen[]>([])
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(event: SyntheticEvent): Promise<void> {
    event.preventDefault()
    setWorking(true)
    setError(null)
    try {
      await join(name, diet, allergens)
    } catch (reason) {
      setError(errorText(reason))
      setWorking(false)
    }
  }

  return (
    <form
      className="space-y-4 rounded-3xl bg-white p-5 shadow-sm"
      onSubmit={(event) => {
        void submit(event)
      }}
    >
      <Field label="Your name">
        <input
          className={inputClass}
          required
          maxLength={30}
          autoComplete="given-name"
          value={name}
          onChange={(e) => {
            setName(e.target.value)
          }}
        />
      </Field>
      <EatingFields diet={diet} allergens={allergens} onDiet={setDiet} onAllergens={setAllergens} />
      <p className="text-sm text-stone-600">
        Dishes that do not fit your diet or allergies are blocked for you. The host sees your name and dishes, not your
        allergies.
      </p>
      {error && <ErrorNote>{error}</ErrorNote>}
      <Button type="submit" className="w-full" disabled={working}>
        {working ? 'One moment…' : 'Join and see the menu'}
      </Button>
    </form>
  )
}
