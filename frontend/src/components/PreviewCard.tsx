import { rupees } from '../lib/format'
import type { Pending, Step } from '../types/shop'
import { DishPhoto } from './DishPhoto'
import { Button } from './ui'

function question(step: Step, { preview }: Pending): { ask: string; button: string } {
  const total = rupees(preview.total)
  switch (step) {
    case 'budget_override':
      return {
        ask: `This is over your ${rupees(preview.effective_budget ?? 0)} limit. Do you want to allow ${total} for this order only?`,
        button: `Allow ${total}`,
      }
    case 'order':
      return { ask: 'Do you want to place this order?', button: `Place order for ${total}` }
    case 'high_value':
      return { ask: `This is a large order. Please confirm the total of ${total} once more.`, button: `Confirm ${total}` }
  }
}

interface PreviewCardProps {
  pending: Pending
  disabled: boolean
  guestName?: (guest: number) => string
  onApprove: (step: Step) => void
  onDismiss: () => void
}

/** The exact order and the one decision it is waiting for. Nothing is ordered before the last step. */
export function PreviewCard({ pending, disabled, guestName, onApprove, onDismiss }: PreviewCardProps) {
  const { preview, steps, next_step: step } = pending
  const { ask, button } = question(step, pending)
  return (
    <section
      aria-label="Order preview"
      className="animate-rise overflow-hidden rounded-3xl bg-white p-4 shadow-lg ring-1 ring-stone-200 sm:p-5"
    >
      <div className="flex items-baseline justify-between gap-3">
        <h3 className="font-display text-lg font-bold text-stone-900">{preview.restaurant_name}</h3>
        {steps.length > 1 && (
          <span className="shrink-0 text-xs font-medium text-stone-500">
            Step {steps.indexOf(step) + 1} of {steps.length}
          </span>
        )}
      </div>
      <ul className="mt-3 space-y-2 text-sm text-stone-700">
        {preview.items.map((item) => (
          <li key={`${item.guest ?? 0} ${item.dish_id}`} className="flex items-center gap-3">
            <DishPhoto name={item.name} className="size-16 rounded-2xl" />
            <span className="min-w-0 flex-1">
              {item.quantity} × {item.name}
              {item.guest && <span className="text-stone-500"> for {guestName?.(item.guest) ?? `friend ${item.guest}`}</span>}
            </span>
            <span className="tabular-nums">{rupees(item.line_total)}</span>
          </li>
        ))}
      </ul>
      <p className="mt-3 flex justify-between border-t-2 border-dashed border-stone-200 pt-3 text-lg font-bold text-stone-900">
        <span>Total</span>
        <span className="tabular-nums">{rupees(preview.total)}</span>
      </p>
      <p className="mt-1 text-sm text-stone-600">
        To {preview.delivery_address}, in about {preview.eta_minutes} minutes
      </p>
      <p className="mt-4 text-sm font-medium text-stone-900">{ask}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          look="call"
          big
          className="flex-1 whitespace-nowrap"
          disabled={disabled}
          onClick={() => {
            onApprove(step)
          }}
        >
          {button}
        </Button>
        <Button look="secondary" big disabled={disabled} onClick={onDismiss}>
          Not now
        </Button>
      </div>
    </section>
  )
}
