import type { ReactNode } from 'react'
import { DishPhoto } from '../components/DishPhoto'
import { Logo } from '../components/Logo'
import { StatusCard, type Tone } from '../components/StatusCard'
import { useBackendStatus } from '../hooks/useBackendStatus'
import type { AppConfig } from '../lib/config'
import type { ApiClient } from '../services/api'

interface LandingPageProps {
  client: ApiClient
  config: AppConfig
  /** The signup and login form. */
  children?: ReactNode
}

const SHOWCASE = [
  'Masala Dosa',
  'Paneer Butter Masala',
  'Hyderabadi Chicken Biryani',
  'Pani Puri',
  'Veg Hakka Noodles',
  'Gulab Jamun',
]

function ErrorText({ message }: { message: string }) {
  return <p>{message}. Check that the backend is running and that CORS allows this origin.</p>
}

export function LandingPage({ client, config, children }: LandingPageProps) {
  const { health, ready, info, loading, refresh } = useBackendStatus(client)

  const backendTone: Tone = health.kind === 'loading' ? 'loading' : health.kind === 'ok' ? 'ok' : 'error'
  const dbTone: Tone =
    ready.kind === 'loading'
      ? 'loading'
      : ready.kind === 'error'
        ? 'error'
        : ready.data === 'connected'
          ? 'ok'
          : 'warn'

  return (
    <div className="min-h-dvh bg-gradient-to-b from-orange-50 via-white to-white text-stone-800">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:left-4 focus:top-4 focus:rounded-md focus:bg-white focus:px-3 focus:py-2 focus:ring-2 focus:ring-orange-700"
      >
        Skip to content
      </a>
      <header className="mx-auto flex max-w-5xl items-center justify-between px-5 py-5 sm:px-8">
        <Logo />
      </header>

      <main id="main" className="mx-auto max-w-5xl px-5 pb-16 sm:px-8">
        <section className="grid items-start gap-10 py-10 sm:py-14 lg:grid-cols-[1fr_26rem]">
          <div>
            <h1 className="max-w-2xl text-4xl font-bold tracking-tight text-stone-900 sm:text-5xl">
              Order food from <span className="text-orange-700">any AI assistant</span>.
            </h1>
            <p className="mt-5 max-w-2xl text-lg leading-relaxed text-stone-600">
              Twiggy Genie turns a sentence like “something spicy under ₹300, vegetarian, no peanuts” into a safe,
              confirmed order, through our own assistant or any MCP-compatible one. Dietary rules, allergens and
              budgets are enforced by the backend, never left to a language model.
            </p>
            <ul className="mt-8 grid max-w-2xl grid-cols-3 gap-3" aria-label="On the menu">
              {SHOWCASE.map((dish) => (
                <li key={dish} className="text-xs font-medium text-stone-700 max-lg:nth-[n+4]:hidden sm:text-sm">
                  <DishPhoto name={dish} className="mb-1.5 aspect-4/3 w-full rounded-2xl" />
                  {dish}
                </li>
              ))}
            </ul>
          </div>
          {children}
        </section>

        <section aria-labelledby="status-heading">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="status-heading" className="text-xl font-semibold text-stone-900">
              System status
            </h2>
            <button
              type="button"
              onClick={refresh}
              disabled={loading}
              className="inline-flex items-center rounded-full bg-orange-700 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-orange-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-orange-700 disabled:cursor-not-allowed disabled:bg-stone-300 disabled:text-stone-600"
            >
              {loading ? 'Checking…' : 'Retry'}
            </button>
          </div>

          <div aria-live="polite" className="mt-4 grid gap-4 sm:grid-cols-3">
            <StatusCard title="Backend API" tone={backendTone} testId="card-backend">
              {health.kind === 'loading' && <p>Contacting the backend…</p>}
              {health.kind === 'ok' && <p>Service “{health.data.service}” is healthy.</p>}
              {health.kind === 'error' && <ErrorText message={health.message} />}
            </StatusCard>

            <StatusCard
              title="Database"
              tone={dbTone}
              badgeLabel={ready.kind === 'ok' ? (ready.data === 'connected' ? 'Connected' : 'Unavailable') : undefined}
              testId="card-database"
            >
              {ready.kind === 'loading' && <p>Checking PostgreSQL…</p>}
              {ready.kind === 'ok' && ready.data === 'connected' && <p>PostgreSQL is reachable.</p>}
              {ready.kind === 'ok' && ready.data === 'unavailable' && (
                <p>The backend is running but cannot reach PostgreSQL yet.</p>
              )}
              {ready.kind === 'error' && <ErrorText message={ready.message} />}
            </StatusCard>

            <StatusCard
              title="Application"
              tone={info.kind === 'loading' ? 'loading' : info.kind === 'ok' ? 'ok' : 'error'}
              badgeLabel={info.kind === 'ok' ? 'Reported' : undefined}
              testId="card-info"
            >
              {info.kind === 'loading' && <p>Reading metadata…</p>}
              {info.kind === 'ok' && (
                <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
                  <dt className="text-stone-500">Name</dt>
                  <dd>{info.data.name}</dd>
                  <dt className="text-stone-500">Version</dt>
                  <dd>{info.data.version}</dd>
                  <dt className="text-stone-500">Environment</dt>
                  <dd>{info.data.environment}</dd>
                </dl>
              )}
              {info.kind === 'error' && <ErrorText message={info.message} />}
            </StatusCard>
          </div>

          <dl className="mt-6 grid gap-x-6 gap-y-1 rounded-xl bg-stone-50 px-4 py-3 text-xs text-stone-600 sm:grid-cols-2">
            <div className="flex gap-2">
              <dt className="font-medium text-stone-700">API base URL</dt>
              <dd className="break-all font-mono" data-testid="api-base-url">
                {config.apiBaseUrl}
              </dd>
            </div>
            <div className="flex gap-2">
              <dt className="font-medium text-stone-700">Frontend build</dt>
              <dd data-testid="frontend-mode">{config.mode}</dd>
            </div>
          </dl>
        </section>
      </main>

      <footer className="border-t border-stone-200 py-6 text-center text-xs text-stone-500">
        A demo with synthetic restaurants. No real food is ordered and nothing is charged.{' '}
        <a className="underline underline-offset-2" href="/photo-credits.html">
          Photo credits
        </a>
      </footer>
    </div>
  )
}
