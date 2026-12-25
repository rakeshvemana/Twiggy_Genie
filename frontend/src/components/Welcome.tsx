import { cuisineDish } from '../lib/photos'
import { DishPhoto } from './DishPhoto'
import { Icon } from './Icon'

/** Everyone can eat vegetarian food. The server still checks each dish against the profile. */
const FAVOURITES = ['Masala Dosa', 'Paneer Butter Masala', 'Veg Hakka Noodles', 'Veg Dum Biryani', 'Pav Bhaji', 'Gulab Jamun']
const CUISINES = ['South Indian', 'North Indian', 'Biryani', 'Chinese', 'Street Food', 'Healthy', 'Desserts']

interface WelcomeProps {
  ideas: string[]
  /** Such as "24° and raining in Pune right now". */
  outside: string | null
  disabled: boolean
  onSay: (text: string) => void
}

/** The start of a conversation: every tap here is a message to Genie. */
export function Welcome({ ideas, outside, disabled, onSay }: WelcomeProps) {
  const focus = 'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-leaf-700'
  return (
    <div className="animate-rise space-y-8 pb-4">
      <div className="relative overflow-hidden rounded-[2rem] bg-leaf-900 p-6 text-white sm:p-9">
        <DishPhoto
          name="Veg Thali"
          className="absolute -right-14 -bottom-16 size-52 rounded-full ring-8 ring-leaf-800 max-sm:hidden sm:size-64"
        />
        <div className="relative sm:max-w-[68%]">
          {outside && <p className="mb-2 text-sm font-semibold text-turmeric-300">{outside}</p>}
          <h1 className="text-3xl leading-tight font-extrabold tracking-tight sm:text-4xl">What would you like to eat?</h1>
          <p className="mt-2 text-leaf-100">I always show you the order before anything is placed.</p>
          <div className="mt-5 flex flex-wrap gap-2">
            {ideas.map((idea) => (
              <button
                key={idea}
                type="button"
                disabled={disabled}
                className="min-h-10 rounded-full bg-white/12 px-4 py-2 text-left text-sm font-semibold transition hover:bg-white/22 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-turmeric-400 disabled:cursor-not-allowed"
                onClick={() => {
                  onSay(idea)
                }}
              >
                {idea}
              </button>
            ))}
          </div>
        </div>
      </div>

      <section aria-labelledby="cuisines-heading">
        <h2 id="cuisines-heading" className="text-xl font-bold text-stone-900">
          Pick a cuisine
        </h2>
        <ul className="-mx-4 mt-3 flex gap-4 overflow-x-auto px-4 pt-1 pb-2 sm:-mx-6 sm:px-6">
          {CUISINES.map((cuisine) => (
            <li key={cuisine} className="shrink-0">
              <button
                type="button"
                disabled={disabled}
                className={`group flex w-20 flex-col items-center gap-2 rounded-2xl text-center text-xs font-semibold text-stone-800 disabled:cursor-not-allowed ${focus}`}
                onClick={() => {
                  onSay(`Show me ${cuisine} food`)
                }}
              >
                <DishPhoto
                  name={cuisineDish(cuisine)}
                  className="size-20 rounded-full ring-2 ring-transparent transition group-hover:ring-turmeric-400"
                />
                {cuisine}
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="favourites-heading">
        <h2 id="favourites-heading" className="text-xl font-bold text-stone-900">
          Or start with a dish
        </h2>
        <ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 sm:gap-4">
          {FAVOURITES.map((dish) => (
            <li key={dish}>
              <button
                type="button"
                className={`group relative block w-full overflow-hidden rounded-3xl text-left disabled:cursor-not-allowed ${focus}`}
                disabled={disabled}
                onClick={() => {
                  onSay(`I would like ${dish}`)
                }}
              >
                <DishPhoto name={dish} className="aspect-square w-full transition duration-500 group-hover:scale-105" />
                <span className="absolute inset-x-0 bottom-0 flex items-end justify-between gap-2 bg-gradient-to-t from-black/80 via-black/50 to-transparent p-3 pt-12 text-sm font-semibold text-white sm:text-base">
                  {dish}
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-turmeric-400 text-leaf-950">
                    <Icon name="plus" className="size-4" />
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  )
}
