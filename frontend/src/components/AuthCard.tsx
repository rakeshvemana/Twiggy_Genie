import { useState } from 'react'
import { errorText, logIn, signUp } from '../services/shop'
import { NEW_PROFILE } from '../types/shop'
import { ProfileFields } from './ProfileFields'
import { Button, ErrorNote, Field, WakingNote, inputClass } from './ui'

export type AuthMode = 'signup' | 'login'

interface AuthCardProps {
  baseUrl: string
  mode: AuthMode
  onMode: (mode: AuthMode) => void
  onSignedIn: (token: string) => void
}

export function AuthCard({ baseUrl, mode, onMode, onSignedIn }: AuthCardProps) {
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
    <section aria-labelledby="auth-heading" className="rounded-3xl bg-white p-6 text-stone-800 shadow-xl sm:p-8">
      {working && (
        <div className="mb-6">
          <WakingNote />
        </div>
      )}
      <h2 id="auth-heading" className="text-2xl font-bold text-stone-900">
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
          className="font-semibold text-leaf-800 underline underline-offset-2"
          onClick={() => {
            onMode(isNew ? 'login' : 'signup')
            setError(null)
          }}
        >
          {isNew ? 'Log in instead' : 'Create an account'}
        </button>
      </p>
    </section>
  )
}
