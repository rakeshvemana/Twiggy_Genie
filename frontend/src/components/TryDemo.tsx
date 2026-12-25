import { useState } from 'react'
import { errorText, tryDemo } from '../services/shop'
import { Button, ErrorNote, WakingNote } from './ui'

interface TryDemoProps {
  baseUrl: string
  onSignedIn: (token: string) => void
}

/** Opens the app with a ready-made profile, for people who only want to look. */
export function TryDemo({ baseUrl, onSignedIn }: TryDemoProps) {
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function open(): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      onSignedIn(await tryDemo(baseUrl))
    } catch (reason) {
      setError(errorText(reason))
      setWorking(false)
    }
  }

  return (
    <div className="max-w-md space-y-3">
      <Button
        look="call"
        big
        className="max-sm:w-full"
        disabled={working}
        onClick={() => {
          void open()
        }}
      >
        Try it without an account
      </Button>
      {working && <WakingNote />}
      {error && <ErrorNote>{error}</ErrorNote>}
      <p className="text-sm text-leaf-200">
        Opens a demo in Bengaluru: vegetarian, allergic to peanuts, budget ₹500. You can change all of it.
      </p>
    </div>
  )
}
