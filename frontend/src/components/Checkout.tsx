import { useState } from 'react'
import { errorText, type Shop } from '../services/shop'
import type { Pending, Step } from '../types/shop'
import { PreviewCard } from './PreviewCard'
import { Button, ErrorNote } from './ui'

interface CheckoutProps {
  shop: Shop
  disabled: boolean
  guestName: (guest: number) => string
  onPlaced: () => void
}

/** Ordering without Genie. The server asks for the same separate decisions either way. */
export function Checkout({ shop, disabled, guestName, onPlaced }: CheckoutProps) {
  const [waiting, setWaiting] = useState<(Pending & { confirmationId: string }) | null>(null)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function run(work: () => Promise<void>): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      await work()
    } catch (reason) {
      setError(errorText(reason))
      setWaiting(null)
    }
    setWorking(false)
  }

  async function review(): Promise<void> {
    const preview = await shop.preview()
    const steps: Step[] = [
      ...(preview.needs_budget_override ? (['budget_override'] as const) : []),
      'order',
      ...(preview.needs_high_value_confirmation ? (['high_value'] as const) : []),
    ]
    setWaiting({ preview, steps, next_step: steps[0] ?? 'order', confirmationId: preview.confirmation_id })
  }

  async function approve(step: Step): Promise<void> {
    if (!waiting) return
    if (step === 'budget_override') {
      await shop.approve(waiting.preview.preview_id, step)
      setWaiting({ ...waiting, next_step: 'order' })
      return
    }
    const answer = await shop.placeOrder(waiting.confirmationId)
    if (answer.status === 'confirmation_required') {
      setWaiting({ ...waiting, next_step: 'high_value', confirmationId: answer.confirmation_id ?? '' })
      return
    }
    setWaiting(null)
    onPlaced()
  }

  return (
    <div className="space-y-3">
      {error && <ErrorNote>{error}</ErrorNote>}
      {waiting ? (
        <PreviewCard
          pending={waiting}
          disabled={working}
          guestName={guestName}
          onApprove={(step) => {
            void run(() => approve(step))
          }}
          onDismiss={() => {
            setWaiting(null)
          }}
        />
      ) : (
        <Button
          look="call"
          big
          className="w-full"
          disabled={disabled || working}
          onClick={() => {
            void run(review)
          }}
        >
          {working ? 'One moment…' : 'Review order'}
        </Button>
      )}
    </div>
  )
}
