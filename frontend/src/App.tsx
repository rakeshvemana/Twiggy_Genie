import { useCallback, useEffect, useMemo, useState } from 'react'
import { AuthCard, type AuthMode } from './components/AuthCard'
import { Logo } from './components/Logo'
import { TryDemo } from './components/TryDemo'
import { forgetConversation } from './hooks/useGenie'
import { loadConfig, type AppConfig } from './lib/config'
import { groupInHash } from './lib/group'
import { readStored, store } from './lib/storage'
import { ConnectPage } from './pages/ConnectPage'
import { GroupPage } from './pages/GroupPage'
import { LandingPage } from './pages/LandingPage'
import { OrderingPage } from './pages/OrderingPage'
import { createApiClient } from './services/api'
import { createShop } from './services/shop'

const TOKEN_KEY = 'twiggy.token'

type Loaded = { ok: true; config: AppConfig } | { ok: false; error: string }

function tryLoadConfig(): Loaded {
  try {
    return { ok: true, config: loadConfig() }
  } catch (error) {
    return { ok: false, error: error instanceof Error ? error.message : 'Invalid configuration' }
  }
}

// Configuration is fixed for the lifetime of the page (it is baked in at build time), so it is
// resolved once at module load rather than inside a component.
const loaded = tryLoadConfig()
const client = loaded.ok ? createApiClient(loaded.config.apiBaseUrl) : null

function SignedIn({ baseUrl, token, onLogOut }: { baseUrl: string; token: string; onLogOut: () => void }) {
  const shop = useMemo(() => createShop({ baseUrl, token, onSignedOut: onLogOut }), [baseUrl, token, onLogOut])
  return <OrderingPage shop={shop} onLogOut={onLogOut} />
}

export default function App() {
  const [token, setToken] = useState(() => readStored(TOKEN_KEY))
  const [authMode, setAuthMode] = useState<AuthMode>('signup')
  const [hash, setHash] = useState(location.hash)
  const groupId = groupInHash(hash)
  useEffect(() => {
    const follow = () => {
      setHash(location.hash)
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', follow)
    return () => {
      window.removeEventListener('hashchange', follow)
    }
  }, [])
  const logOut = useCallback(() => {
    store(TOKEN_KEY, null)
    forgetConversation()
    setToken(null)
  }, [])

  if (!loaded.ok || !client) {
    return (
      <main className="mx-auto max-w-xl p-8">
        <Logo />
        <h1 className="mt-8 text-2xl font-bold text-stone-900">Configuration error</h1>
        <p role="alert" className="mt-3 rounded-lg bg-rose-50 p-4 text-rose-900">
          {loaded.ok ? 'Invalid configuration' : loaded.error}
        </p>
      </main>
    )
  }
  const { apiBaseUrl } = loaded.config
  if (groupId) return <GroupPage key={groupId} baseUrl={apiBaseUrl} groupId={groupId} />
  if (hash === '#connect') return <ConnectPage baseUrl={apiBaseUrl} />
  if (token) return <SignedIn baseUrl={apiBaseUrl} token={token} onLogOut={logOut} />
  const signIn = (issued: string) => {
    store(TOKEN_KEY, issued)
    setToken(issued)
  }
  return (
    <LandingPage
      client={client}
      config={loaded.config}
      demo={<TryDemo baseUrl={apiBaseUrl} onSignedIn={signIn} />}
      onAccount={setAuthMode}
    >
      <AuthCard baseUrl={apiBaseUrl} mode={authMode} onMode={setAuthMode} onSignedIn={signIn} />
    </LandingPage>
  )
}
