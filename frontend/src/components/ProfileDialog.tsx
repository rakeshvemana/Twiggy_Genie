import { useEffect, useRef, useState, type SyntheticEvent } from 'react'
import { errorText, type Shop } from '../services/shop'
import type { Account } from '../types/shop'
import { ProfileFields } from './ProfileFields'
import { Button, ErrorNote } from './ui'

interface ProfileDialogProps {
  shop: Shop
  account: Account
  onSaved: (account: Account) => void
  onClose: () => void
}

export function ProfileDialog({ shop, account, onSaved, onClose }: ProfileDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [profile, setProfile] = useState(account.profile)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    dialog.current?.showModal()
  }, [])

  async function save(event: SyntheticEvent): Promise<void> {
    event.preventDefault()
    setSaving(true)
    setError(null)
    try {
      onSaved(await shop.saveProfile(profile))
      onClose()
    } catch (reason) {
      setError(errorText(reason))
      setSaving(false)
    }
  }

  return (
    <dialog
      ref={dialog}
      onClose={onClose}
      aria-labelledby="profile-heading"
      className="m-auto w-[min(34rem,calc(100vw-2rem))] rounded-[2rem] p-6 shadow-2xl backdrop:bg-leaf-950/60"
    >
      <h2 id="profile-heading" className="text-xl font-semibold text-stone-900">
        Your profile
      </h2>
      <p className="mt-1 text-sm text-stone-600">
        Your diet and allergies apply to every search and order. Only you can change them, never Genie.
      </p>
      <form
        className="mt-5 space-y-4"
        onSubmit={(event) => {
          void save(event)
        }}
      >
        <ProfileFields profile={profile} onChange={setProfile} />
        {error && <ErrorNote>{error}</ErrorNote>}
        <div className="flex justify-end gap-2">
          <Button look="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" disabled={saving}>
            {saving ? 'Saving…' : 'Save'}
          </Button>
        </div>
      </form>
    </dialog>
  )
}
