import { useState, type ReactNode } from 'react'
import type { AuthMode } from '../components/AuthCard'
import { DishPhoto } from '../components/DishPhoto'
import { Icon, type IconName } from '../components/Icon'
import { Logo, LogoMark } from '../components/Logo'
import { StatusCard, type Tone } from '../components/StatusCard'
import { useBackendStatus } from '../hooks/useBackendStatus'
import { Button } from '../components/ui'
import type { AppConfig } from '../lib/config'
import type { ApiClient } from '../services/api'

interface LandingPageProps {
  client: ApiClient
  config: AppConfig
  /** Opens the app without an account. */
  demo?: ReactNode
  onAccount?: (mode: AuthMode) => void
  /** The signup and login form. */
  children?: ReactNode
}

const STRIP = [
  'Masala Dosa',
  'Hyderabadi Chicken Biryani',
  'Pani Puri',
  'Paneer Butter Masala',
  'Veg Hakka Noodles',
  'Gulab Jamun',
  'Butter Chicken',
  'Idli Sambar',
  'Prawn Curry',
  'Pav Bhaji',
  'Rasmalai',
  'Veg Thali',
]

const FEATURES: { icon: IconName; dish: string; title: string; text: string }[] = [
  {
    icon: 'shield',
    dish: 'Quinoa Salad',
    title: 'Safe for how you eat',
    text: 'Your diet, allergies and budget are checked by the server on every dish. The AI cannot skip them.',
  },
  {
    icon: 'friends',
    dish: 'Pani Puri',
    title: 'One order, many friends',
    text: 'Share a link. Friends add their own dishes without an account, and you place the order.',
  },
  {
    icon: 'mic',
    dish: 'Masala Dosa',
    title: 'Type it or say it',
    text: 'Tell Genie what you feel like. It can also suggest food for the weather in your city.',
  },
]

/** One example, played once. The dish, restaurant and price are from the demo data. */
function ExampleChat() {
  const step = (delay: number) => ({ className: 'animate-rise', style: { animationDelay: `${delay}s` } })
  return (
    <figure className="relative mx-auto w-full max-w-md">
      <DishPhoto
        name="Hyderabadi Chicken Biryani"
        className="absolute -top-12 -right-20 size-48 rounded-full ring-8 ring-leaf-900 max-lg:hidden"
      />
      <DishPhoto name="Masala Dosa" className="absolute -bottom-14 -left-20 size-44 rounded-full ring-8 ring-leaf-900 max-lg:hidden" />
      <div className="relative space-y-3 rounded-[2rem] bg-page p-5 text-stone-800 shadow-2xl">
        <div className="flex items-center gap-2.5 pb-1">
          <LogoMark className="size-8" />
          <span className="font-semibold">Genie</span>
        </div>
        <p {...step(0.3)}>
          <span className="ml-auto block w-fit max-w-[85%] rounded-3xl rounded-br-lg bg-leaf-700 px-4 py-2.5 text-white">
            Something with paneer under ₹300, no peanuts
          </span>
        </p>
        <p {...step(1)}>
          <span className="block w-fit max-w-[85%] rounded-3xl rounded-bl-lg bg-white px-4 py-2.5 shadow-sm">
            Kadai Paneer fits. Shall I order it?
          </span>
        </p>
        <div {...step(1.6)}>
          <div className="overflow-hidden rounded-3xl bg-white shadow-md">
            <DishPhoto name="Kadai Paneer" className="h-36 w-full" />
            <div className="p-4">
              <p className="flex justify-between font-semibold">
                <span>Kadai Paneer</span>
                <span>₹184</span>
              </p>
              <p className="text-sm text-stone-600">Chaat House 49, Bengaluru</p>
              <span className="mt-3 block rounded-full bg-turmeric-400 py-2.5 text-center text-sm font-semibold text-leaf-950">
                Place order for ₹184
              </span>
            </div>
          </div>
        </div>
      </div>
      <figcaption className="sr-only">An example of a conversation with Genie</figcaption>
    </figure>
  )
}

function DishStrip() {
  const row = (hidden: boolean) => (
    <ul className="flex shrink-0 gap-4 pr-4" aria-label="On the menu" aria-hidden={hidden || undefined}>
      {STRIP.map((dish) => (
        <li key={dish} className="w-44 shrink-0 sm:w-56">
          <DishPhoto name={dish} className="aspect-4/3 w-full rounded-3xl" />
          <span className="mt-2 block text-sm font-semibold text-stone-800">{dish}</span>
        </li>
      ))}
    </ul>
  )
  return (
    <div className="overflow-hidden py-12 motion-reduce:overflow-x-auto">
      <div className="flex w-max animate-strip hover:[animation-play-state:paused]">
        {row(false)}
        {row(true)}
      </div>
    </div>
  )
}

function ConnectAssistant({ url }: { url: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <section aria-labelledby="connect-heading" className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
      <div className="grid items-center gap-8 rounded-[2rem] bg-turmeric-400 p-7 text-leaf-950 sm:p-12 lg:grid-cols-2">
        <div>
          <h2 id="connect-heading" className="text-3xl font-bold tracking-tight sm:text-4xl">
            Already use Claude? Order from there.
          </h2>
          <p className="mt-3 text-lg">
            Add this address as a custom connector, sign in with your Twiggy account, and ask for food. It works with
            any assistant that supports MCP.
          </p>
        </div>
        <div className="flex gap-2 rounded-3xl bg-white p-2 pl-5 max-sm:flex-col max-sm:p-4 sm:items-center">
          <code className="min-w-0 flex-1 font-mono text-sm break-all">{url}</code>
          <Button
            onClick={() => {
              void navigator.clipboard.writeText(url).then(
                () => {
                  setCopied(true)
                },
                () => undefined, // The address stays on screen to copy by hand.
              )
            }}
          >
            <Icon name={copied ? 'check' : 'copy'} className="mr-2 size-4" />
            {copied ? 'Copied' : 'Copy address'}
          </Button>
        </div>
      </div>
    </section>
  )
}

function ErrorText({ message }: { message: string }) {
  return <p>{message}. Check that the backend is running and that CORS allows this origin.</p>
}

export function LandingPage({ client, config, demo, onAccount, children }: LandingPageProps) {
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

  const account = (mode: AuthMode) => {
    onAccount?.(mode)
    document.getElementById('account')?.scrollIntoView()
  }

  return (
    <div className="min-h-dvh bg-page text-stone-800">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:absolute focus:top-4 focus:left-4 focus:z-20 focus:rounded-md focus:bg-white focus:px-3 focus:py-2 focus:ring-2 focus:ring-leaf-700"
      >
        Skip to content
      </a>
      <header className="bg-leaf-900 text-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-5 py-5 sm:px-8">
          <Logo />
          <button
            type="button"
            className="min-h-10 rounded-full px-4 text-sm font-semibold ring-1 ring-white/40 transition ring-inset hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-turmeric-400"
            onClick={() => {
              account('login')
            }}
          >
            I have an account
          </button>
        </div>
      </header>

      <main id="main">
        <div className="overflow-hidden bg-leaf-900 text-white">
        <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 pt-8 pb-16 sm:px-8 lg:grid-cols-[1.1fr_1fr] lg:pt-14 lg:pb-28">
          <div className="animate-rise">
            <h1 className="text-5xl leading-[1.02] font-extrabold tracking-tight sm:text-6xl xl:text-7xl">
              Order food from <span className="text-turmeric-400">any AI assistant</span>.
            </h1>
            <p className="mt-6 max-w-lg text-lg leading-relaxed text-leaf-100">
              Say what you feel like eating. Genie finds a dish that fits your diet, allergies and budget, shows you the
              order, and places it only when you say yes.
            </p>
            <div className="mt-8">{demo}</div>
          </div>
            <ExampleChat />
          </div>
        </div>

        <DishStrip />

        <section aria-label="What Genie does" className="mx-auto grid max-w-6xl gap-5 px-5 sm:px-8 md:grid-cols-3">
          {FEATURES.map(({ icon, dish, title, text }) => (
            <article key={title} className="overflow-hidden rounded-[2rem] bg-white">
              <DishPhoto name={dish} className="h-44 w-full" />
              <div className="p-6">
                <span className="relative -mt-12 mb-4 flex size-12 items-center justify-center rounded-2xl bg-leaf-900 text-turmeric-400">
                  <Icon name={icon} className="size-6" />
                </span>
                <h2 className="text-xl font-bold text-stone-900">{title}</h2>
                <p className="mt-2 leading-relaxed text-stone-600">{text}</p>
              </div>
            </article>
          ))}
        </section>

        <ConnectAssistant url={`${config.apiBaseUrl}/mcp`} />

        {children && (
          <div id="account" className="scroll-mt-6 bg-leaf-900 py-14 text-white">
            <div className="mx-auto grid max-w-6xl items-start gap-10 px-5 sm:px-8 lg:grid-cols-[1fr_28rem]">
              <div className="lg:sticky lg:top-14">
                <h2 className="text-4xl font-bold tracking-tight sm:text-5xl">Tell Genie once. It remembers.</h2>
                <p className="mt-4 max-w-md text-lg leading-relaxed text-leaf-100">
                  Your city, what you eat, what you avoid and your usual budget apply to every order, in this app and in
                  every assistant you connect.
                </p>
              </div>
              {children}
            </div>
          </div>
        )}

        <section aria-labelledby="status-heading" className="mx-auto max-w-6xl px-5 py-14 sm:px-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 id="status-heading" className="text-2xl font-bold text-stone-900">
              System status
            </h2>
            <button
              type="button"
              onClick={refresh}
              disabled={loading}
              className="inline-flex items-center rounded-full bg-leaf-700 px-4 py-2 text-sm font-semibold text-white shadow-sm transition hover:bg-leaf-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-leaf-700 disabled:cursor-not-allowed disabled:bg-stone-300 disabled:text-stone-600"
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

          <dl className="mt-6 grid gap-x-6 gap-y-1 rounded-xl bg-white px-4 py-3 text-xs text-stone-600 sm:grid-cols-2">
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
