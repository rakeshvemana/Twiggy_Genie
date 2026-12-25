/** One photo per kind of dish, named after it: `masala-dosa.webp`. Sources are in public/photo-credits.html. */
const FILES = import.meta.glob<string>('../assets/dishes/*.webp', { eager: true, query: '?url', import: 'default' })

const slugOf = (name: string) =>
  name
    .replace(/\s*\(.*$/, '') // sizes, as in "Masala Dosa (Large)"
    .trim()
    .toLowerCase()
    .replace(/\s+/g, '-')

const PHOTOS = new Map(
  Object.entries(FILES).map(([path, url]) => [path.slice(path.lastIndexOf('/') + 1, -'.webp'.length), url]),
)

/** Longest names first, so that "Mysore Masala Dosa" is not also read as "Masala Dosa". */
const KNOWN = [...PHOTOS.keys()].map((slug) => slug.replaceAll('-', ' ')).sort((a, b) => b.length - a.length)

export const dishPhoto = (name: string): string | undefined => PHOTOS.get(slugOf(name))

/** The dishes with a photo that a message names, in the order it names them. */
export function dishesIn(text: string): string[] {
  let rest = text.toLowerCase()
  const found: [number, string][] = []
  for (const dish of KNOWN) {
    const at = rest.indexOf(dish)
    if (at < 0) continue
    found.push([at, text.slice(at, at + dish.length)])
    rest = rest.replaceAll(dish, ' '.repeat(dish.length))
  }
  return found.sort(([a], [b]) => a - b).map(([, dish]) => dish)
}

const CUISINE_DISH: Record<string, string> = {
  Biryani: 'Hyderabadi Chicken Biryani',
  Chinese: 'Veg Hakka Noodles',
  Desserts: 'Gulab Jamun',
  Healthy: 'Quinoa Salad',
  'North Indian': 'Paneer Butter Masala',
  Seafood: 'Prawn Curry',
  'South Indian': 'Masala Dosa',
  'Street Food': 'Pani Puri',
}

/** A dish that stands for the cuisine of a restaurant. */
export const cuisineDish = (cuisine: string): string => CUISINE_DISH[cuisine] ?? cuisine
