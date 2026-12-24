import { useEffect, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'

const LOOKS = {
  primary: 'bg-orange-700 text-white shadow-sm hover:bg-orange-800 disabled:bg-stone-300 disabled:text-stone-600',
  secondary: 'bg-white text-stone-800 ring-1 ring-inset ring-stone-300 hover:bg-stone-50 disabled:text-stone-400',
  quiet: 'text-stone-600 hover:bg-stone-100 hover:text-stone-900 disabled:text-stone-400',
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  look?: keyof typeof LOOKS
}

export function Button({ look = 'primary', className = '', type = 'button', ...rest }: ButtonProps) {
  return (
    <button
      type={type}
      className={`inline-flex min-h-10 items-center justify-center rounded-lg px-4 py-2 text-sm font-semibold transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-700 disabled:cursor-not-allowed ${LOOKS[look]} ${className}`}
      {...rest}
    />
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
  'mt-1 block w-full rounded-lg border border-stone-300 bg-white px-3 py-2 text-base font-normal text-stone-900 focus:border-orange-700 focus:outline-2 focus:outline-orange-700 sm:text-sm'

export function ErrorNote({ children }: { children: ReactNode }) {
  return (
    <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-sm text-rose-900">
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
    <p role="status" className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900">
      The server is waking up. This can take about a minute, and the page continues by itself.
    </p>
  )
}
