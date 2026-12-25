import { useEffect, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'

/** `call` is for the main step of a screen, such as placing the order. */
const LOOKS = {
  call: 'bg-turmeric-400 text-leaf-950 shadow-sm hover:bg-turmeric-300 disabled:bg-stone-200 disabled:text-stone-500',
  primary: 'bg-leaf-700 text-white shadow-sm hover:bg-leaf-800 disabled:bg-stone-300 disabled:text-stone-600',
  secondary: 'bg-white text-stone-800 ring-1 ring-inset ring-stone-300 hover:bg-stone-50 disabled:text-stone-400',
  soft: 'bg-leaf-50 text-leaf-800 hover:bg-leaf-100 disabled:bg-stone-100 disabled:text-stone-400',
  onDark: 'text-white hover:bg-white/15 focus-visible:outline-turmeric-400 disabled:text-white/50',
  quiet: 'text-stone-600 hover:bg-stone-100 hover:text-stone-900 disabled:text-stone-400',
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  look?: keyof typeof LOOKS
  /** For the one button that a screen is about. */
  big?: boolean
}

export function Button({ look = 'primary', big = false, className = '', type = 'button', ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex items-center justify-center rounded-full font-semibold ${big ? 'min-h-13 px-6 py-3 text-base' : 'min-h-10 px-4 py-2 text-sm'} transition active:scale-[0.97] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-leaf-700 disabled:cursor-not-allowed ${LOOKS[look]} ${className}`}
      {...rest}
    />
  )
}

interface QuantityProps {
  name: string
  quantity: number
  max: number
  disabled: boolean
  /** Zero means remove. */
  onChange: (quantity: number) => void
}

export function Quantity({ name, quantity, max, disabled, onChange }: QuantityProps) {
  const step = (by: 1 | -1) => (
    <button
      type="button"
      className="size-9 rounded-full text-lg leading-none font-semibold text-leaf-800 transition hover:bg-leaf-100 focus-visible:outline-2 focus-visible:outline-leaf-700 disabled:cursor-not-allowed disabled:text-stone-400"
      aria-label={`One ${by > 0 ? 'more' : 'less'} ${name}`}
      disabled={disabled || (by > 0 && quantity >= max)}
      onClick={() => {
        onChange(quantity + by)
      }}
    >
      {by > 0 ? '+' : '−'}
    </button>
  )
  return (
    <div className="flex shrink-0 items-center rounded-full bg-leaf-50">
      {step(-1)}
      <span className="min-w-6 text-center text-sm font-semibold tabular-nums">{quantity}</span>
      {step(1)}
    </div>
  )
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="block text-sm font-medium text-stone-800">
      {label}
      {children}
      {hint && <span className="mt-1 block text-xs font-normal text-stone-500">{hint}</span>}
    </label>
  )
}

export const inputClass =
  'mt-1 block w-full rounded-xl border border-stone-300 bg-white px-3 py-2 text-base font-normal text-stone-900 focus:border-leaf-700 focus:outline-2 focus:outline-leaf-700 sm:text-sm'

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-900">
      {children}
    </p>
  )
}

const SLOW_MS = 3_000

/** Explains a long wait. It stays hidden during a normal one. */
export function WakingNote() {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => {
      setSlow(true)
    }, SLOW_MS)
    return () => {
      clearTimeout(timer)
    }
  }, [])
  if (!slow) return null
  return (
    <p role="status" className="rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-900">
      The server is waking up. This can take about a minute, and the page continues by itself.
    </p>
  )
}
