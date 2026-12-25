const PATHS = {
  bag: 'M6 8h12l1 12H5L6 8Zm3 0V7a3 3 0 0 1 6 0v1',
  bike: 'M6 17.5a2.5 2.5 0 1 0 0-.01M18 17.5a2.5 2.5 0 1 0 0-.01M8.5 17.500h5L16 9h-3M16 9l2 6M4 11h6v4',
  chat: 'M4 5h16v11H9l-5 4V5Z',
  check: 'm5 12.5 4.5 4.500L19 7.5',
  chilli: 'M15 7c3 1 4 3 3 6-1.5 4.5-7 7-13 7 5-2 6-4 6.5-8 .4-3 1.5-5 3.5-5Zm0 0c0-2 1-3 3-3',
  plug: 'M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0V8ZM12 17v4',
  copy: 'M9 9h11v11H9zM15 9V4H4v11h5',
  friends: 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM2.5 20c0-3.5 2.5-6 6.5-6s6.5 2.5 6.5 6M16 4.500a3.5 3.5 0 0 1 0 6.500M18 14.500c2.3.8 3.5 2.8 3.5 5.5',
  home: 'm4 11 8-7 8 7v9h-5v-6H9v6H4v-9Z',
  mic: 'M12 3a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V6a3 3 0 0 1 3-3ZM5 11a7 7 0 0 0 14 0M12 18v3',
  out: 'M10 4H5v16h5M14 8l4 4-4 4M18 12H9',
  person: 'M12 11.500a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4.5 20.500c0-4 3-6.5 7.5-6.500s7.5 2.5 7.5 6.5',
  pin: 'M12 21c4.5-4.5 7-7.8 7-11a7 7 0 0 0-14 0c0 3.2 2.5 6.5 7 11Zm0-8.500a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Z',
  plus: 'M12 5v14M5 12h14',
  pot: 'M4 10h16v6a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4v-6ZM2 10h20M9 6.500V4M15 6.500V4',
  receipt: 'M6 3h12v18l-3-2-3 2-3-2-3 2V3Zm3 5h6M9 12h6',
  send: 'M12 19V5M6 11l6-6 6 6',
  shield: 'M12 3 5 6v5c0 5 3 8 7 10 4-2 7-5 7-10V6l-7-3Zm-3 9 2.2 2.200L15.5 10',
  star: 'm12 4 2.5 5.2 5.5.8-4 4 1 5.7-5-2.8-5 2.8 1-5.7-4-4 5.5-.8L12 4Z',
  store: 'M4 10v10h16V10M3 10l2-6h14l2 6H3Zm6 10v-6h6v6',
}

export type IconName = keyof typeof PATHS

/** Decorative: a control that shows only an icon needs its own label. */
export function Icon({ name, className = 'size-5' }: { name: IconName; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      className={`shrink-0 ${className}`}
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  )
}
