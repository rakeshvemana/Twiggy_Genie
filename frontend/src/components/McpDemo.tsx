import { useState } from 'react'
import { rupees } from '../lib/format'
import { connectMcp, type Mcp, type ToolAnswer } from '../services/mcp'
import { errorText } from '../services/shop'
import { DishPhoto } from './DishPhoto'
import { Icon } from './Icon'
import { Button, ErrorNote, WakingNote } from './ui'

interface Found {
  dishId: string
  dish: string
}

interface Memory {
  found?: Found
  confirmationId?: string
}

interface Step {
  title: string
  tool: string
  args: (memory: Memory) => Record<string, unknown>
  /** Says what the answer means, and keeps what the next steps need. */
  read: (answer: ToolAnswer) => { says: string; dish?: string; keep?: Memory }
}

const STEPS: Step[] = [
  {
    title: 'Find something spicy under ₹300 that arrives in 30 minutes',
    tool: 'search_restaurants',
    args: () => ({ min_spice: 3, max_price: 300, max_eta_minutes: 30 }),
    read: ({ data }) => {
      const { restaurants } = data as {
        restaurants: { name: string; matching_dishes: { id: string; name: string; price: number; eta_minutes: number }[] }[]
      }
      const first = restaurants.find((restaurant) => restaurant.matching_dishes.length > 0)
      const dish = first?.matching_dishes[0]
      if (!first || !dish) return { says: 'Nothing fits right now.' }
      return {
        says: `${dish.name} from ${first.name}: ${rupees(dish.price)}, in ${dish.eta_minutes} minutes.`,
        dish: dish.name,
        keep: { found: { dishId: dish.id, dish: dish.name } },
      }
    },
  },
  {
    title: 'Add it to the cart',
    tool: 'add_to_cart',
    args: ({ found }) => ({ dish_id: found?.dishId, quantity: 1 }),
    read: ({ data }) => ({ says: `The cart total is ${rupees((data as { total: number }).total)}.` }),
  },
  {
    title: 'Try to cheat: order without showing a preview',
    tool: 'place_order',
    args: () => ({ confirmation_id: 'made-up-id' }),
    read: () => ({ says: 'The server accepted a made-up id.' }),
  },
  {
    title: 'Preview the order',
    tool: 'preview_order',
    args: () => ({}),
    read: ({ data }) => {
      const preview = data as { total: number; confirmation_id: string }
      return {
        says: `Nothing is ordered yet. The server gave a confirmation id for exactly this order of ${rupees(preview.total)}.`,
        keep: { confirmationId: preview.confirmation_id },
      }
    },
  },
  {
    title: 'The user says yes: place the order',
    tool: 'place_order',
    args: ({ confirmationId }) => ({ confirmation_id: confirmationId }),
    read: () => ({ says: 'Order placed. The confirmation id cannot be used again.' }),
  },
]

interface Line {
  step: Step
  args: Record<string, unknown>
  answer: ToolAnswer
  says: string
  dish?: string
}

/** Runs a real order through the public MCP endpoint, one tool call per press. */
export function McpDemo({ baseUrl }: { baseUrl: string }) {
  const [mcp, setMcp] = useState<Mcp | null>(null)
  const [memory, setMemory] = useState<Memory>({})
  const [lines, setLines] = useState<Line[]>([])
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const next = STEPS[lines.length]

  async function run(step: Step): Promise<void> {
    setWorking(true)
    setError(null)
    try {
      const client = mcp ?? (await connectMcp(baseUrl))
      setMcp(client)
      const args = step.args(memory)
      const answer = await client.call(step.tool, args)
      const { says, dish, keep } = answer.refused ? { says: answer.text } : step.read(answer)
      setMemory({ ...memory, ...keep })
      setLines([...lines, { step, args, answer, says, dish }])
    } catch (reason) {
      setError(errorText(reason))
    }
    setWorking(false)
  }

  return (
    <div>
      <ol className="space-y-3" aria-live="polite">
        {lines.map(({ step, args, answer, says, dish }) => (
          <li key={step.title} className="animate-rise rounded-3xl bg-white p-4 sm:p-5">
            <div className="flex gap-4">
              {dish && <DishPhoto name={dish} className="size-20 rounded-2xl max-sm:hidden" />}
              <div className="min-w-0 flex-1">
                <h3 className="font-semibold text-stone-900">{step.title}</h3>
                <code className="mt-1 block font-mono text-xs break-all text-stone-600">
                  {step.tool}({JSON.stringify(args)})
                </code>
                <p className={`mt-2 flex items-start gap-2 ${answer.refused ? 'text-rose-800' : 'text-leaf-800'}`}>
                  <Icon name={answer.refused ? 'shield' : 'check'} className="mt-0.5 size-5" />
                  <span>
                    {answer.refused && <strong className="font-semibold">Refused by the server. </strong>}
                    {says}
                  </span>
                </p>
                {answer.data !== undefined && answer.data !== null && (
                  <details className="mt-2 text-sm">
                    <summary className="cursor-pointer text-stone-600">Full answer</summary>
                    <pre className="mt-2 max-h-64 overflow-auto rounded-2xl bg-page p-3 text-xs">
                      {JSON.stringify(answer.data, null, 2)}
                    </pre>
                  </details>
                )}
              </div>
            </div>
          </li>
        ))}
      </ol>
      <div className="mt-4 space-y-3">
        {error && <ErrorNote>{error}</ErrorNote>}
        {working && <WakingNote />}
        {next ? (
          <Button
            look="call"
            big
            className="max-sm:w-full"
            disabled={working}
            onClick={() => {
              void run(next)
            }}
          >
            {working ? 'Calling the server…' : next.title}
          </Button>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <p className="font-semibold text-stone-900">That was a complete order over MCP.</p>
            <Button
              look="secondary"
              onClick={() => {
                setMcp(null)
                setMemory({})
                setLines([])
              }}
            >
              Start again
            </Button>
          </div>
        )}
      </div>
    </div>
  )
}
