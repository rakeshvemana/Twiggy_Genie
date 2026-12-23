import { useState } from 'react'
import { clockTime, rupees } from '../lib/format'
import { errorText, type Shop } from '../services/shop'
import type { Order, OrderStatus } from '../types/shop'
import { Button, ErrorNote } from './ui'

const STAGES: [OrderStatus, string][] = [
  ['PLACED', 'Order placed'],
  ['ACCEPTED', 'Accepted by the restaurant'],
  ['PREPARING', 'Being prepared'],
  ['OUT_FOR_DELIVERY', 'On its way'],
  ['DELIVERED', 'Delivered'],
]

interface OrderCardProps {
  shop: Shop
  order: Order
  /** The order was changed here, so the list must be read again. */
  onChange: () => void
}

export function OrderCard({ shop, order, onChange }: OrderCardProps) {
  const [error, setError] = useState<string | null>(null)
  const [cancelling, setCancelling] = useState(false)

  const stage = STAGES.findIndex(([status]) => status === order.status)
  const cancelled = order.status === 'CANCELLED'

  async function cancel(): Promise<void> {
    setCancelling(true)
    setError(null)
    try {
      await shop.cancelOrder(order.order_id)
      onChange()
    } catch (reason) {
      setError(errorText(reason))
    }
    setCancelling(false)
  }

  return (
    <article className="rounded-2xl border border-stone-200 bg-white p-4 shadow-sm" data-testid="order">
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="font-semibold text-stone-900">{order.restaurant_name}</h3>
        <span className="tabular-nums text-stone-900">{rupees(order.total)}</span>
      </div>
      <p className="mt-1 text-sm text-stone-600">
        {order.items.map((item) => `${item.quantity} × ${item.name}`).join(', ')}
      </p>
      {!cancelled && (
        <div className="mt-3 grid grid-cols-5 gap-1" aria-hidden="true">
          {STAGES.map(([status], index) => (
            <span
              key={status}
              className={`h-1.5 rounded-full ${index <= stage ? 'bg-emerald-600' : 'bg-stone-200'}`}
            />
          ))}
        </div>
      )}
      <div className="mt-2 flex min-h-10 flex-wrap items-center justify-between gap-2 text-sm">
        <p aria-live="polite">
          <strong className="font-semibold text-stone-900">{cancelled ? 'Cancelled' : STAGES[stage]?.[1]}</strong>
          {!cancelled && order.status !== 'DELIVERED' && (
            <span className="text-stone-600">, expected around {clockTime(order.estimated_delivery_at)}</span>
          )}
        </p>
        {order.can_cancel && (
          <Button
            look="quiet"
            disabled={cancelling}
            onClick={() => {
              void cancel()
            }}
          >
            Cancel order
          </Button>
        )}
      </div>
      {error && <ErrorNote>{error}</ErrorNote>}
    </article>
  )
}
