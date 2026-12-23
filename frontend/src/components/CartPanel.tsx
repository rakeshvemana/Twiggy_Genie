import { useState, type ReactNode, type SyntheticEvent } from 'react'
import { rupees } from '../lib/format'
import { errorText, type Shop } from '../services/shop'
import type { Cart } from '../types/shop'
import { Button, ErrorNote, inputClass } from './ui'

const MAX_QUANTITY = 20

interface CartPanelProps {
  shop: Shop
  cart: Cart | null
  /** True while Genie works, because it may be changing the cart. */
  locked: boolean
  /** Shown when there is nothing to list. */
  empty: ReactNode
  guestName: (guest: number) => string
  /** The user's own allergens: friends' dishes may contain them, but travel in the same bag. */
  avoid: string[]
  onChange: (cart: Cart) => void
}

export function CartPanel({ shop, cart, locked, empty, guestName, avoid, onChange }: CartPanelProps) {
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [limit, setLimit] = useState<string | null>(null)
  const disabled = locked || working

  async function change(run: () => Promise<Cart>): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      onChange(await run())
      setLimit(null)
    } catch (reason) {
      setError(errorText(reason))
    }
    setWorking(false)
  }

  function saveLimit(event: SyntheticEvent): void {
    event.preventDefault()
    void change(() => shop.setOrderLimit(limit ? Number(limit) : null))
  }

  if (!cart) return <p className="text-sm text-stone-500">Loading your cart…</p>

  return (
    <div className="space-y-4">
      {error && <ErrorNote>{error}</ErrorNote>}
      {!cart.restaurant ? (
        empty
      ) : (
        <>
          <p className="font-semibold text-stone-900">{cart.restaurant.name}</p>
          {!cart.restaurant.accepting_orders && <ErrorNote>This restaurant is closed right now.</ErrorNote>}
          <ul className="divide-y divide-stone-200">
            {cart.items.map((item) => (
              <li key={`${item.guest ?? 0} ${item.dish_id}`} className="py-3 first:pt-0">
                <div className="flex justify-between gap-3 text-sm">
                  <span className="font-medium text-stone-900">{item.name}</span>
                  <span className="tabular-nums">{rupees(item.line_total)}</span>
                </div>
                {item.problems.map((problem) => (
                  <p key={problem} className="mt-1 text-xs text-rose-800">
                    {problem}
                  </p>
                ))}
                {item.guest ? (
                  <p className="mt-1 text-xs text-stone-600">
                    {item.quantity} for {guestName(item.guest)}
                    {item.allergens.some((allergen) => avoid.includes(allergen)) && (
                      <strong className="block font-medium text-amber-800">
                        Contains {item.allergens.filter((a) => avoid.includes(a)).join(', ').replaceAll('_', ' ')}, which you
                        avoid. Keep it apart.
                      </strong>
                    )}
                  </p>
                ) : (
                <div className="mt-2 flex items-center gap-1">
                  <Button
                    look="secondary"
                    className="size-10 px-0"
                    aria-label={`One less ${item.name}`}
                    disabled={disabled}
                    onClick={() => {
                      void change(() =>
                        item.quantity > 1
                          ? shop.setQuantity(item.dish_id, item.quantity - 1)
                          : shop.removeDish(item.dish_id),
                      )
                    }}
                  >
                    −
                  </Button>
                  <span className="w-8 text-center text-sm tabular-nums">{item.quantity}</span>
                  <Button
                    look="secondary"
                    className="size-10 px-0"
                    aria-label={`One more ${item.name}`}
                    disabled={disabled || item.quantity >= MAX_QUANTITY}
                    onClick={() => {
                      void change(() => shop.setQuantity(item.dish_id, item.quantity + 1))
                    }}
                  >
                    +
                  </Button>
                  <Button
                    look="quiet"
                    className="ml-auto"
                    aria-label={`Remove ${item.name}`}
                    disabled={disabled}
                    onClick={() => {
                      void change(() => shop.removeDish(item.dish_id))
                    }}
                  >
                    Remove
                  </Button>
                </div>
                )}
              </li>
            ))}
          </ul>
          <p className="flex justify-between border-t border-stone-200 pt-3 font-semibold text-stone-900">
            <span>Total</span>
            <span className="tabular-nums">{rupees(cart.total)}</span>
          </p>
        </>
      )}

      <div className="rounded-xl bg-stone-50 p-3 text-sm">
        {limit === null ? (
          <div className="flex items-center justify-between gap-2">
            <p className={cart.over_budget ? 'font-medium text-rose-800' : 'text-stone-700'}>
              {cart.effective_budget === null
                ? 'No limit for this order'
                : `${cart.over_budget ? 'Over the' : 'Order'} limit of ${rupees(cart.effective_budget)}`}
            </p>
            <Button
              look="quiet"
              disabled={disabled}
              onClick={() => {
                setLimit(cart.effective_budget?.toString() ?? '')
              }}
            >
              Change
            </Button>
          </div>
        ) : (
          <form onSubmit={saveLimit}>
            <label>
              Limit for this order (₹)
              <input
                className={inputClass}
                type="number"
                inputMode="numeric"
                min={1}
                max={1_000_000}
                autoFocus
                value={limit}
                onChange={(e) => {
                  setLimit(e.target.value)
                }}
              />
            </label>
            <p className="mt-1 text-xs text-stone-500">Leave it empty to use your usual budget.</p>
            <div className="mt-2 flex justify-end gap-2">
              <Button
                look="quiet"
                onClick={() => {
                  setLimit(null)
                }}
              >
                Cancel
              </Button>
              <Button type="submit" look="secondary" disabled={disabled}>
                Save limit
              </Button>
            </div>
          </form>
        )}
      </div>
    </div>
  )
}
