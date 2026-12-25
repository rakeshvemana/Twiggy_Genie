export function LogoMark({ className = 'size-9' }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" focusable="false" className={`shrink-0 ${className}`}>
      <rect width="32" height="32" rx="10" fill="#ffb81c" />
      <path d="M16 25V14" stroke="#0b3b2a" strokeWidth="2.4" strokeLinecap="round" />
      <path d="M16 15c0-4.2 2.8-6.6 7-6.8-.1 4.3-2.7 6.8-7 6.8Z" fill="#0b3b2a" />
      <path d="M16 18.5c0-3.4-2.3-5.4-5.8-5.6.1 3.5 2.3 5.6 5.8 5.6Z" fill="#17734a" />
    </svg>
  )
}

/** The name takes the text colour around it. `compact` keeps only the symbol on phones, where a header also needs room for buttons. */
export function Logo({ compact = false }: { compact?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <LogoMark />
      <span className={`font-display text-xl font-bold tracking-tight ${compact ? 'max-sm:sr-only' : ''}`}>Twiggy Genie</span>
    </span>
  )
}
