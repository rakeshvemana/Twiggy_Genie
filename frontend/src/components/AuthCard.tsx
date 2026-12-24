import { useState } from 'react'
import { errorText, logIn, signUp, tryDemo } from '../services/shop'
import { NEW_PROFILE } from '../types/shop'
import { ProfileFields } from './ProfileFields'
import { Button, ErrorNote, Field, WakingNote, inputClass } from './ui'

interface AuthCardProps {
  baseUrl: string
  onSignedIn: (token: string) => void
}

export function AuthCard({ baseUrl, onSignedIn }: AuthCardProps) {
  const [mode, setMode] = useState<'signup' | 'login'>('signup')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [profile, setProfile] = useState(NEW_PROFILE)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const isNew = mode === 'signup'

  async function open(getToken: () => Promise<string>): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      onSignedIn(await getToken())
    } catch (reason) {
      setError(errorText(reason))
      setWorking(false)
    }
  }

  return (
    <section aria-labelledby="auth-heading" className="rounded-2xl border border-stone-200 bg-white p-6 shadow-sm">
      <div className="mb-6 rounded-xl bg-orange-50 p-4">
        <Button
          className="w-full"
          disabled={working}
          onClick={() => {
            void open(() => tryDemo(baseUrl))
          }}
        >
          Try it without an account
        </Button>
        <p className="mt-2 text-sm text-stone-700">
          Opens a demo in Bengaluru: vegetarian, allergic to peanuts, budget ₹500. You can change all of it.
        </p>
      </div>
      {working && (
        <div className="mb-6">
          <WakingNote />
        </div>
      )}
      <h2 id="auth-heading" className="text-xl font-semibold text-stone-900">
        {isNew ? 'Create your account' : 'Log in'}
      </h2>
      <form
        className="mt-5 space-y-4"
        onSubmit={(event) => {
          event.preventDefault()
          void open(() => (isNew ? signUp(baseUrl, email, password, profile) : logIn(baseUrl, email, password)))
        }}
      >
        <Field label="Email">
          <input
            className={inputClass}
            type="email"
            autoComplete="email"
            required
            value={email}
            onChange={(e) => {
              setEmail(e.target.value)
            }}
          />
        </Field>
        <Field label="Password" hint={isNew ? 'At least 8 characters.' : undefined}>
          <input
            className={inputClass}
            type="password"
            autoComplete={isNew ? 'new-password' : 'current-password'}
            required
            minLength={isNew ? 8 : undefined}
            maxLength={128}
            value={password}
            onChange={(e) => {
              setPassword(e.target.value)
            }}
          />
        </Field>
        {isNew && <ProfileFields profile={profile} onChange={setProfile} />}
        {error && <ErrorNote>{error}</ErrorNote>}
        <Button type="submit" className="w-full" disabled={working}>
          {working ? 'One moment…' : isNew ? 'Create account' : 'Log in'}
        </Button>
      </form>
      <p className="mt-4 text-sm text-stone-600">
        {isNew ? 'Already have an account?' : 'New here?'}{' '}
        <button
          type="button"
          className="font-semibold text-orange-800 underline underline-offset-2"
          onClick={() => {
            setMode(isNew ? 'login' : 'signup')
            setError(null)
          }}
        >
          {isNew ? 'Log in instead' : 'Create an account'}
        </button>
      </p>
    </section>
  )
}
