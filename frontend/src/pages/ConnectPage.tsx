import { useState } from 'react'
import { CopyRow } from '../components/CopyRow'
import { Icon } from '../components/Icon'
import { Logo } from '../components/Logo'
import { McpDemo } from '../components/McpDemo'
import { Button, ErrorNote } from '../components/ui'
import { errorText, tryDemo } from '../services/shop'

const TOOLS: [string, string][] = [
  ['search_restaurants', 'Finds open restaurants and dishes that are safe for the user'],
  ['get_menu', 'Shows a menu, and why a dish does not fit'],
  ['add_to_cart', 'Adds a dish'],
  ['update_cart_item', 'Changes how many'],
  ['remove_from_cart', 'Takes a dish out'],
  ['view_cart', 'Shows the cart and the budget'],
  ['preview_order', 'Shows the exact order and gives a confirmation id'],
  ['place_order', 'Orders, only with that confirmation id'],
  ['track_order', 'Follows the delivery'],
  ['cancel_order', 'Cancels until the kitchen starts'],
]

const ASK = 'Order something spicy under ₹300 that arrives in 30 minutes. No peanuts, I am vegetarian.'

const CLAUDE_STEPS = [
  <>
    Open{' '}
    <a
      href="https://claude.ai/customize/connectors"
      target="_blank"
      rel="noreferrer"
      className="font-semibold text-leaf-800 underline underline-offset-2"
    >
      Connectors in Claude
    </a>
    .
  </>,
  'Choose Add, then Add custom connector, and paste the address above.',
  'Press Connect. A Twiggy page opens: log in with your Twiggy account and allow it.',
  'Start a new chat and ask for food. Claude shows the order and waits for your yes.',
]

function TestToken({ baseUrl }: { baseUrl: string }) {
  const [token, setToken] = useState<string | null>(null)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function create(): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      setToken(await tryDemo(baseUrl))
    } catch (reason) {
      setError(errorText(reason))
    }
    setWorking(false)
  }

  return (
    <div className="mt-4 space-y-3">
      {error && <ErrorNote>{error}</ErrorNote>}
      {token ? (
        <>
          <CopyRow text={token} label="Copy token" />
          <CopyRow
            text={`claude mcp add --transport http twiggy ${baseUrl}/mcp --header "Authorization: Bearer ${token}"`}
            label="Copy for Claude Code"
          />
        </>
      ) : (
        <Button
          look="secondary"
          disabled={working}
          onClick={() => {
            void create()
          }}
        >
          {working ? 'One moment…' : 'Create a test token'}
        </Button>
      )}
    </div>
  )
}

/** How to order from an AI assistant, with a real order over MCP to try on the page. */
export function ConnectPage({ baseUrl }: { baseUrl: string }) {
  return (
    <div className="min-h-dvh bg-page text-stone-800">
      <header className="bg-leaf-900 text-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-5 py-5 sm:px-8">
          <Logo />
          <a
            href="#"
            className="inline-flex min-h-10 items-center rounded-full px-4 text-sm font-semibold ring-1 ring-white/40 ring-inset hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-turmeric-400"
          >
            Back to Genie
          </a>
        </div>
      </header>
      <main>
        <div className="bg-leaf-900 text-white">
          <div className="mx-auto max-w-5xl px-5 pt-6 pb-14 sm:px-8 sm:pb-20">
            <h1 className="max-w-3xl text-4xl leading-[1.05] font-extrabold tracking-tight sm:text-6xl">
              Order from the <span className="text-turmeric-400">AI you already use</span>.
            </h1>
            <p className="mt-5 max-w-xl text-lg leading-relaxed text-leaf-100">
              Twiggy is an MCP server. Give your assistant this address, and it can search, fill your cart and order,
              with your diet, allergies and budget always checked by Twiggy.
            </p>
            <div className="mt-7 max-w-2xl">
              <CopyRow text={`${baseUrl}/mcp`} label="Copy address" />
            </div>
          </div>
        </div>

        <div className="mx-auto max-w-5xl space-y-16 px-5 py-14 sm:px-8">
          <section aria-labelledby="try-heading">
            <h2 id="try-heading" className="text-3xl font-bold tracking-tight text-stone-900">
              See it work, right here
            </h2>
            <p className="mt-2 mb-5 max-w-2xl text-stone-600">
              Each press sends one real tool call to the live MCP server, as Claude would, for a new test user:
              vegetarian, allergic to peanuts, budget ₹500.
            </p>
            <McpDemo baseUrl={baseUrl} />
          </section>

          <section aria-labelledby="claude-heading" className="grid gap-8 lg:grid-cols-2">
            <div>
              <h2 id="claude-heading" className="text-3xl font-bold tracking-tight text-stone-900">
                Connect Claude
              </h2>
              <ol className="mt-5 space-y-4">
                {CLAUDE_STEPS.map((step, index) => (
                  <li key={index} className="flex gap-3">
                    <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-leaf-900 text-sm font-bold text-turmeric-400">
                      {index + 1}
                    </span>
                    <span className="pt-1">{step}</span>
                  </li>
                ))}
              </ol>
            </div>
            <div className="self-start rounded-[2rem] bg-turmeric-400 p-6 text-leaf-950 sm:p-8">
              <h3 className="font-display text-xl font-bold">Then ask</h3>
              <p className="mt-2 text-lg leading-relaxed">“{ASK}”</p>
              <p className="mt-4 text-sm">
                Orders from Claude also appear in this app, when you log in with the same account. Other assistants that
                support MCP connect with the same address.
              </p>
            </div>
          </section>

          <section aria-labelledby="tools-heading">
            <h2 id="tools-heading" className="text-3xl font-bold tracking-tight text-stone-900">
              What an assistant can do
            </h2>
            <dl className="mt-5 grid gap-x-8 sm:grid-cols-2">
              {TOOLS.map(([name, does]) => (
                <div key={name} className="border-t border-stone-200 py-3">
                  <dt className="font-mono text-sm font-semibold text-leaf-800">{name}</dt>
                  <dd className="text-stone-600">{does}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-5 flex items-start gap-2 font-medium text-stone-900">
              <Icon name="shield" className="mt-0.5 size-5 text-leaf-700" />
              An assistant cannot raise your budget or skip the preview.
            </p>
          </section>

          <section aria-labelledby="developer-heading">
            <h2 id="developer-heading" className="text-3xl font-bold tracking-tight text-stone-900">
              For developers and testers
            </h2>
            <p className="mt-2 max-w-2xl text-stone-600">
              Developer tools such as Claude Code and MCP Inspector can use a bearer token. This one belongs to a new
              test user and works for 24 hours.
            </p>
            <TestToken baseUrl={baseUrl} />
          </section>
        </div>
      </main>
    </div>
  )
}
