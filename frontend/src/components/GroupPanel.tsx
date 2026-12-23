import { useState } from 'react'
import { rupees } from '../lib/format'
import { groupLink } from '../lib/group'
import { errorText, type Shop } from '../services/shop'
import type { Group } from '../types/shop'
import { Button, ErrorNote, inputClass } from './ui'

interface GroupPanelProps {
  shop: Shop
  group: Group
  /** After any change. The friends' dishes are part of the cart. */
  onChange: () => void
}

/** The host's side of a group order: the link, and who has added what. */
export function GroupPanel({ shop, group, onChange }: GroupPanelProps) {
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const link = groupLink(group.id)
  const invitation = `Add your dishes to our ${group.restaurant_name} order: ${link}`

  async function run(work: () => Promise<unknown>): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      await work()
      onChange()
    } catch (reason) {
      setError(errorText(reason))
    }
    setWorking(false)
  }

  async function copy(): Promise<void> {
    try {
      await navigator.clipboard.writeText(link)
      setCopied(true)
    } catch {
      setError('Could not copy. Select the link and copy it yourself.')
    }
  }

  return (
    <section aria-label="Group order" className="rounded-2xl border border-orange-200 bg-orange-50 p-4">
      <h3 className="font-semibold text-stone-900">Ordering with friends</h3>
      <p className="mt-1 text-sm text-stone-700">
        Friends add dishes from {group.restaurant_name} without an account. Each dish is checked against that friend’s
        own diet and allergies. You place the order.
      </p>
      {error && (
        <div className="mt-3">
          <ErrorNote>{error}</ErrorNote>
        </div>
      )}
      <input
        className={`${inputClass} mt-3`}
        aria-label="Link for friends"
        readOnly
        value={link}
        onFocus={(e) => {
          e.target.select()
        }}
      />
      <div className="mt-2 flex flex-wrap gap-2">
        <Button
          onClick={() => {
            void copy()
          }}
        >
          {copied ? 'Copied' : 'Copy link'}
        </Button>
        <a
          href={`https://wa.me/?text=${encodeURIComponent(invitation)}`}
          target="_blank"
          rel="noreferrer"
          className="inline-flex min-h-10 items-center rounded-lg bg-white px-4 py-2 text-sm font-semibold text-stone-800 ring-1 ring-stone-300 ring-inset hover:bg-stone-50 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-700"
        >
          Send on WhatsApp
        </a>
      </div>

      {group.guests.length === 0 ? (
        <p className="mt-4 text-sm text-stone-700">Nobody has joined yet.</p>
      ) : (
        <ul className="mt-4 divide-y divide-orange-200" aria-label="Friends">
          {group.guests.map((guest) => (
            <li key={guest.id} className="flex items-center justify-between gap-2 py-2 text-sm">
              <span className="min-w-0 truncate font-medium text-stone-900">{guest.name}</span>
              <span className="ml-auto tabular-nums">
                {guest.items.length === 0 ? 'Choosing…' : `Owes ${rupees(guest.total)}`}
              </span>
              <Button
                look="quiet"
                className="px-2"
                aria-label={`Remove ${guest.name}`}
                disabled={working}
                onClick={() => {
                  void run(() => shop.removeGuest(guest.id))
                }}
              >
                Remove
              </Button>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-3 flex flex-wrap gap-2">
        <Button
          look="secondary"
          disabled={working}
          onClick={() => {
            void run(() => shop.lockGroup(!group.locked))
          }}
        >
          {group.locked ? 'Let friends change dishes' : 'Stop changes'}
        </Button>
        <Button
          look="quiet"
          disabled={working}
          onClick={() => {
            void run(() => shop.endGroup())
          }}
        >
          End group
        </Button>
      </div>
    </section>
  )
}
