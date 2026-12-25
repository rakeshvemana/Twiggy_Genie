import { useEffect, useRef, useState } from 'react'
import { rupees } from '../lib/format'
import { errorText, type Shop } from '../services/shop'
import type { Cart, Menu, MenuDish } from '../types/shop'
import { DishMenu } from './DishMenu'
import { Button, ErrorNote } from './ui'

interface MenuDialogProps {
  shop: Shop
  restaurantId: string
  cart: Cart | null
  onChange: (cart: Cart) => void
  onClose: () => void
}

/** Choosing dishes by hand, without Genie. */
export function MenuDialog({ shop, restaurantId, cart, onChange, onClose }: MenuDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [menu, setMenu] = useState<Menu | null>(null)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    dialog.current?.showModal()
  }, [])

  useEffect(() => {
    shop.menu(restaurantId).then(setMenu, (reason: unknown) => {
      setError(errorText(reason))
    })
  }, [shop, restaurantId])

  const mine = Object.fromEntries((cart?.items ?? []).filter((i) => i.guest === null).map((i) => [i.dish_id, i.quantity]))

  async function change(dish: MenuDish, quantity: number): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      onChange(
        await (quantity === 0
          ? shop.removeDish(dish.id)
          : mine[dish.id]
            ? shop.setQuantity(dish.id, quantity)
            : shop.addDish(dish.id)),
      )
    } catch (reason) {
      setError(errorText(reason))
    }
    setWorking(false)
  }

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      aria-labelledby="menu-heading"
      className="m-auto max-h-[90dvh] w-[min(56rem,calc(100vw-1.5rem))] rounded-[2rem] bg-page px-4 pb-6 text-stone-800 shadow-2xl backdrop:bg-leaf-950/60 sm:px-6"
    >
      <div className="sticky top-0 z-10 -mx-4 flex items-center justify-between gap-3 bg-leaf-900 px-4 py-4 text-white sm:-mx-6 sm:px-6">
        <div className="min-w-0">
          <h2 id="menu-heading" className="truncate text-2xl font-bold">
            {menu?.restaurant.name ?? 'Menu'}
          </h2>
          {cart && cart.items.length > 0 && (
            <p role="status" className="text-sm text-leaf-100 tabular-nums">
              Your cart: {rupees(cart.total)}
            </p>
          )}
        </div>
        <Button look="call" onClick={onClose}>
          Done
        </Button>
      </div>
      <div className="space-y-3 pt-4">
        {error && <ErrorNote>{error}</ErrorNote>}
        {!menu && !error && <p className="text-sm text-stone-500">Loading the menu…</p>}
        {menu && (
          <DishMenu
            dishes={menu.dishes}
            chosen={mine}
            max={20}
            disabled={working}
            onQuantity={(dish, quantity) => {
              void change(dish, quantity)
            }}
          />
        )}
      </div>
    </dialog>
  )
}
