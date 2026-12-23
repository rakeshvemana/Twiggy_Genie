import { useState } from 'react'
import { rupees } from '../lib/format'
import type { MenuDish } from '../types/shop'
import { Button, inputClass } from './ui'

interface DishMenuProps {
  dishes: MenuDish[]
  /** How many of each dish the person already has. */
  chosen: Record<string, number>
  max: number
  disabled: boolean
  onQuantity: (dish: MenuDish, quantity: number) => void
}

const matches = (dish: MenuDish, words: string) =>
  words
    .toLowerCase()
    .split(/\s+/)
    .every((word) => dish.name.toLowerCase().includes(word))

/** A menu. Dishes the person must not eat stay visible, with the server's reason. */
export function DishMenu({ dishes, chosen, max, disabled, onQuantity }: DishMenuProps) {
  const [words, setWords] = useState('')
  const [safeOnly, setSafeOnly] = useState(false)
  const found = dishes.filter((dish) => matches(dish, words.trim()) && (dish.allowed || !safeOnly))
  const blocked = dishes.filter((dish) => !dish.allowed).length

  return (
    <div>
      <input
        type="search"
        className={inputClass}
        aria-label="Find a dish"
        placeholder="Find a dish"
        value={words}
        onChange={(e) => {
          setWords(e.target.value)
        }}
      />
      {blocked > 0 && (
        <label className="mt-3 flex items-center gap-2 text-sm text-stone-700">
          <input
            type="checkbox"
            className="size-4 accent-orange-700"
            checked={safeOnly}
            onChange={(e) => {
              setSafeOnly(e.target.checked)
            }}
          />
          Hide the {blocked} {blocked === 1 ? 'dish' : 'dishes'} that do not fit
        </label>
      )}
      <ul className="mt-3 divide-y divide-stone-200">
        {found.map((dish) => {
          const quantity = chosen[dish.id] ?? 0
          return (
            <li key={dish.id} className="flex items-center justify-between gap-3 py-3">
              <div className="min-w-0">
                <p className={`text-sm font-medium ${dish.allowed ? 'text-stone-900' : 'text-stone-500'}`}>{dish.name}</p>
                <p className="mt-0.5 text-xs text-stone-600">
                  {rupees(dish.price)} · spice {dish.spice_level} of 5
                  {dish.allergens.length > 0 && ` · ${dish.allergens.join(', ').replaceAll('_', ' ')}`}
                </p>
                {dish.problems.map((problem) => (
                  <p key={problem} className="mt-1 text-xs font-medium text-rose-800">
                    Not for you: {problem}
                  </p>
                ))}
              </div>
              {quantity > 0 ? (
                <div className="flex shrink-0 items-center">
                  <Button
                    look="secondary"
                    className="size-10 px-0"
                    aria-label={`One less ${dish.name}`}
                    disabled={disabled}
                    onClick={() => {
                      onQuantity(dish, quantity - 1)
                    }}
                  >
                    −
                  </Button>
                  <span className="w-8 text-center text-sm tabular-nums">{quantity}</span>
                  <Button
                    look="secondary"
                    className="size-10 px-0"
                    aria-label={`One more ${dish.name}`}
                    disabled={disabled || quantity >= max}
                    onClick={() => {
                      onQuantity(dish, quantity + 1)
                    }}
                  >
                    +
                  </Button>
                </div>
              ) : (
                dish.allowed && (
                  <Button
                    look="secondary"
                    className="shrink-0"
                    aria-label={`Add ${dish.name}`}
                    disabled={disabled}
                    onClick={() => {
                      onQuantity(dish, 1)
                    }}
                  >
                    Add
                  </Button>
                )
              )}
            </li>
          )
        })}
      </ul>
      {found.length === 0 && <p className="py-4 text-sm text-stone-600">No dish matches.</p>}
    </div>
  )
}
