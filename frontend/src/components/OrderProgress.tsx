import type { OrderStatus } from '../types/shop'
import { Icon, type IconName } from './Icon'

const STAGES: { status: OrderStatus; icon: IconName }[] = [
  { status: 'PLACED', icon: 'receipt' },
  { status: 'ACCEPTED', icon: 'store' },
  { status: 'PREPARING', icon: 'pot' },
  { status: 'OUT_FOR_DELIVERY', icon: 'bike' },
  { status: 'DELIVERED', icon: 'home' },
]

/** Decorative: the status is always written next to it. */
export function OrderProgress({ status }: { status: OrderStatus }) {
  const now = STAGES.findIndex((stage) => stage.status === status)
  return (
    <div className="relative mt-4 flex justify-between" aria-hidden="true">
      <span className="absolute inset-x-4 top-1/2 h-1 -translate-y-1/2 rounded-full bg-stone-200" />
      <span className="absolute inset-x-4 top-1/2 h-1 -translate-y-1/2">
        <span
          className="block h-full rounded-full bg-leaf-600 transition-[width] duration-700"
          style={{ width: `${(now / (STAGES.length - 1)) * 100}%` }}
        />
      </span>
      {STAGES.map((stage, index) => (
        <span
          key={stage.status}
          className={`relative flex size-9 items-center justify-center rounded-full ring-4 ring-white transition duration-500 ${
            index === now
              ? 'scale-110 bg-turmeric-400 text-leaf-950'
              : index < now
                ? 'bg-leaf-600 text-white'
                : 'bg-stone-200 text-stone-500'
          }`}
        >
          <Icon name={stage.icon} className="size-4.5" />
        </span>
      ))}
    </div>
  )
}
