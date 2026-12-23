import { Logo } from './components/Logo'
import { loadConfig, type AppConfig } from './lib/config'
import { LandingPage } from './pages/LandingPage'
import { createApiClient } from './services/api'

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

export default function App() {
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
  return <LandingPage client={client} config={loaded.config} />
}
