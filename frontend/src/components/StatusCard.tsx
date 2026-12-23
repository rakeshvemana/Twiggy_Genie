import type { ReactNode } from 'react'

export type Tone = 'loading' | 'ok' | 'warn' | 'error'

const TONES: Record<Tone, { badge: string; label: string; dot: string }> = {
  loading: { badge: 'bg-stone-100 text-stone-700 ring-stone-300', label: 'Checking…', dot: 'bg-stone-400 animate-pulse' },
  ok: { badge: 'bg-emerald-50 text-emerald-800 ring-emerald-300', label: 'Operational', dot: 'bg-emerald-600' },
  warn: { badge: 'bg-amber-50 text-amber-900 ring-amber-300', label: 'Degraded', dot: 'bg-amber-600' },
  error: { badge: 'bg-rose-50 text-rose-800 ring-rose-300', label: 'Unavailable', dot: 'bg-rose-600' },
}

interface StatusCardProps {
  title: string
  tone: Tone
  /** Overrides the default badge text for the tone (e.g. "Connected"). */
  badgeLabel?: string
  children?: ReactNode
  testId: string
}

/** A titled status tile. The badge always carries text, so colour is never the only signal. */
export function StatusCard({ title, tone, badgeLabel, children, testId }: StatusCardProps) {
  const t = TONES[tone]
  return (
    <section
      aria-label={title}
      data-testid={testId}
      data-tone={tone}
      className="rounded-2xl border border-stone-200 bg-white p-5 shadow-sm"
    >
      <div className="flex items-start justify-between gap-3">
        <h3 className="text-sm font-semibold text-stone-900">{title}</h3>
        <span
          role="status"
          className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset ${t.badge}`}
        >
          <span className={`size-2 rounded-full ${t.dot}`} aria-hidden="true" />
          {badgeLabel ?? t.label}
        </span>
      </div>
      <div className="mt-3 min-h-10 text-sm text-stone-600">{children}</div>
    </section>
  )
}
