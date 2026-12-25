import { useState } from 'react'
import { rupees } from '../lib/format'
import type { MenuDish } from '../types/shop'
import { DishPhoto } from './DishPhoto'
import { Icon } from './Icon'
import { Button, Quantity, inputClass } from './ui'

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
            className="size-4 accent-leaf-700"
            checked={safeOnly}
            onChange={(e) => {
              setSafeOnly(e.target.checked)
            }}
          />
          Hide the {blocked} {blocked === 1 ? 'dish' : 'dishes'} that do not fit
        </label>
      )}
      <ul className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4">
        {found.map((dish) => {
          const quantity = chosen[dish.id] ?? 0
          return (
            <li
              key={dish.id}
              className={`flex flex-col group overflow-hidden rounded-3xl bg-white transition hover:shadow-lg ${quantity > 0 ? 'ring-3 ring-turmeric-400' : 'ring-1 ring-stone-200'}`}
            >
              <DishPhoto name={dish.name} className={`aspect-4/3 w-full ${dish.allowed ? '' : 'opacity-50 grayscale'}`} />
              <div className="flex flex-1 flex-col p-3">
                <p className={`text-sm font-semibold ${dish.allowed ? 'text-stone-900' : 'text-stone-500'}`}>{dish.name}</p>
                <p className="mt-1 flex items-center" role="img" aria-label={`Spice ${dish.spice_level} of 5`}>
                  {[1, 2, 3, 4, 5].map((level) => (
                    <Icon
                      key={level}
                      name="chilli"
                      className={`size-4 ${level <= dish.spice_level ? 'text-red-600' : 'text-stone-300'}`}
                    />
                  ))}
                </p>
                {dish.allergens.length > 0 && (
                  <p className="mt-1 text-xs text-stone-600">Contains {dish.allergens.join(', ').replaceAll('_', ' ')}</p>
                )}
                {dish.problems.map((problem) => (
                  <p key={problem} className="mt-1 text-xs font-medium text-rose-800">
                    Not for you: {problem}
                  </p>
                ))}
                <div className="mt-auto flex min-h-13 flex-wrap items-end justify-between gap-1 pt-2">
                  <span className="py-2 text-base font-bold text-stone-900 tabular-nums">{rupees(dish.price)}</span>
                  {quantity > 0 ? (
                    <Quantity
                      name={dish.name}
                      quantity={quantity}
                      max={max}
                      disabled={disabled}
                      onChange={(next) => {
                        onQuantity(dish, next)
                      }}
                    />
                  ) : (
                    dish.allowed && (
                      <Button
                        look="soft"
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
                </div>
              </div>
            </li>
          )
        })}
      </ul>
      {found.length === 0 && <p className="py-4 text-sm text-stone-600">No dish matches.</p>}
    </div>
  )
}
