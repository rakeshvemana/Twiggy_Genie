/** `compact` keeps only the symbol on phones, where a header also needs room for buttons. */
export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <svg width="32" height="32" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
        <rect width="32" height="32" rx="9" fill="#c2410c" />
        <path d="M16 25V14" stroke="#fff7ed" strokeWidth="2.2" strokeLinecap="round" />
        <path d="M16 15c0-4.2 2.8-6.6 7-6.8-.1 4.3-2.7 6.8-7 6.8Z" fill="#fff7ed" />
        <path d="M16 18.5c0-3.4-2.3-5.4-5.8-5.6.1 3.5 2.3 5.6 5.8 5.6Z" fill="#fdba74" />
      </svg>
      <span className={`text-lg font-semibold tracking-tight text-stone-900 ${compact ? 'max-sm:sr-only' : ''}`}>Twiggy Genie</span>
    </span>
  )
}
