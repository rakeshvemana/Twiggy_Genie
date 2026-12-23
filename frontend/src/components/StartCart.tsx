import { useEffect, useState } from 'react'
import { errorText, type Shop } from '../services/shop'
import type { RestaurantOption } from '../types/shop'
import { Button, ErrorNote, Field, inputClass } from './ui'

interface StartCartProps {
  shop: Shop
  onOpenMenu: (restaurantId: string) => void
  onStarted: () => void
}

/** For an empty cart: pick a restaurant by hand, alone or with friends. */
export function StartCart({ shop, onOpenMenu, onStarted }: StartCartProps) {
  const [options, setOptions] = useState<RestaurantOption[]>([])
  const [chosen, setChosen] = useState('')
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    shop.restaurants().then(
      (found) => {
        setOptions(found)
        setChosen((now) => now || (found[0]?.id ?? ''))
      },
      (reason: unknown) => {
        setError(errorText(reason))
      },
    )
  }, [shop])

  async function start(): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      await shop.startGroup(chosen)
      onStarted()
    } catch (reason) {
      setError(errorText(reason))
    }
    setWorking(false)
  }

  return (
    <div className="space-y-3">
      <p className="text-sm text-stone-600">Your cart is empty. Tell Genie what you feel like eating, or choose here.</p>
      {error && <ErrorNote>{error}</ErrorNote>}
      {options.length > 0 && (
        <>
          <Field label="Restaurant">
            <select
              className={inputClass}
              value={chosen}
              onChange={(e) => {
                setChosen(e.target.value)
              }}
            >
              {options.map((option) => (
                <option key={option.id} value={option.id}>
                  {option.name} · {option.cuisine} · {option.rating}★
                </option>
              ))}
            </select>
          </Field>
          <div className="flex flex-wrap gap-2">
            <Button
              look="secondary"
              onClick={() => {
                onOpenMenu(chosen)
              }}
            >
              See the menu
            </Button>
            <Button
              look="secondary"
              disabled={working}
              onClick={() => {
                void start()
              }}
            >
              Order with friends
            </Button>
          </div>
        </>
      )}
    </div>
  )
}
