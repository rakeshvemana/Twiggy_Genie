import { Icon, type IconName } from './Icon'

export type Tab = 'chat' | 'cart' | 'orders'

const TABS: { tab: Tab; label: string; icon: IconName }[] = [
  { tab: 'chat', label: 'Genie', icon: 'chat' },
  { tab: 'cart', label: 'Cart', icon: 'bag' },
  { tab: 'orders', label: 'Orders', icon: 'receipt' },
]

interface TabBarProps {
  current: Tab
  /** Dishes in the cart. */
  count: number
  onTab: (tab: Tab) => void
}

/** Phones show one part of the app at a time. */
export function TabBar({ current, count, onTab }: TabBarProps) {
  return (
    <nav
      aria-label="Sections"
      className="grid grid-cols-3 border-t border-stone-200 bg-white pb-[env(safe-area-inset-bottom)] lg:hidden"
    >
      {TABS.map(({ tab, label, icon }) => (
        <button
          key={tab}
          type="button"
          aria-label={tab === 'cart' && count > 0 ? `${label} (${count})` : label}
          aria-current={tab === current ? 'page' : undefined}
          className="flex flex-col items-center gap-0.5 py-2 text-xs font-semibold text-stone-500 focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-leaf-700 aria-[current=page]:text-leaf-800"
          onClick={() => {
            onTab(tab)
          }}
        >
          <span className={`relative rounded-full px-5 py-1 transition ${tab === current ? 'bg-leaf-100' : ''}`}>
            <Icon name={icon} />
            {tab === 'cart' && count > 0 && (
              <span className="absolute top-0 right-2 min-w-4.5 rounded-full bg-turmeric-400 px-1 text-[0.6875rem] leading-4.5 text-leaf-950">
                {count}
              </span>
            )}
          </span>
          {label}
        </button>
      ))}
    </nav>
  )
}
