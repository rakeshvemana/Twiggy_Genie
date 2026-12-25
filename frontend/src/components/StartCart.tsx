import { useEffect, useState } from 'react'
import { cuisineDish } from '../lib/photos'
import { errorText, type Shop } from '../services/shop'
import type { RestaurantOption } from '../types/shop'
import { DishPhoto } from './DishPhoto'
import { Button, ErrorNote } from './ui'

const FIRST = 5

interface StartCartProps {
  shop: Shop
  onOpenMenu: (restaurantId: string) => void
  onStarted: () => void
}

/** For an empty cart: pick a restaurant by hand, alone or with friends. */
export function StartCart({ shop, onOpenMenu, onStarted }: StartCartProps) {
  const [options, setOptions] = useState<RestaurantOption[]>([])
  const [all, setAll] = useState(false)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    shop.restaurants().then(setOptions, (reason: unknown) => {
      setError(errorText(reason))
    })
  }, [shop])

  async function start(restaurantId: string): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      await shop.startGroup(restaurantId)
      onStarted()
    } catch (reason) {
      setError(errorText(reason))
    }
    setWorking(false)
  }

  return (
    <div className="space-y-3">
      <p className="text-sm text-stone-600">Your cart is empty. Tell Genie what you feel like eating, or pick a restaurant.</p>
      {error && <ErrorNote>{error}</ErrorNote>}
      <ul className="space-y-2">
        {(all ? options : options.slice(0, FIRST)).map((option) => (
          <li key={option.id} className="flex items-center gap-3 rounded-3xl bg-page p-2 transition hover:bg-leaf-50">
            <DishPhoto name={cuisineDish(option.cuisine)} className="size-20 rounded-2xl" />
            <div className="min-w-0 flex-1">
              <p className="truncate font-semibold text-stone-900">{option.name}</p>
              <p className="text-xs text-stone-600">
                {option.cuisine} · {option.rating}★
              </p>
              <div className="mt-1.5 flex gap-1">
                <Button
                  look="secondary"
                  className="min-h-9 py-1"
                  aria-label={`See the menu of ${option.name}`}
                  onClick={() => {
                    onOpenMenu(option.id)
                  }}
                >
                  Menu
                </Button>
                <Button
                  look="quiet"
                  className="min-h-9 px-3 py-1"
                  aria-label={`Order from ${option.name} with friends`}
                  disabled={working}
                  onClick={() => {
                    void start(option.id)
                  }}
                >
                  With friends
                </Button>
              </div>
            </div>
          </li>
        ))}
      </ul>
      {!all && options.length > FIRST && (
        <Button
          look="secondary"
          className="w-full"
          onClick={() => {
            setAll(true)
          }}
        >
          Show all {options.length} restaurants
        </Button>
      )}
    </div>
  )
}
