import type { Weather } from '../types/shop'

const FOR_WEATHER = {
  rain: 'Something hot and spicy for this rain',
  hot: 'Something light and mild for this heat',
  cold: 'Something warm and spicy for this cold',
}

/** "24° and raining in Pune", or null when there is nothing worth saying. */
export function weatherLine({ kind, temperature }: Weather, city: string): string | null {
  if (!kind || kind === 'mild' || temperature === null) return null
  return `${temperature}°${kind === 'rain' ? ' and raining' : ''} in ${city} right now`
}

/** Requests to start from, matched to the time of day on the user's device and the city's weather. */
export function ideasFor(hour: number, weather?: Weather): string[] {
  const now =
    hour >= 5 && hour < 11
      ? ['Idli sambar for breakfast', 'A masala dosa, within 30 minutes', 'A light breakfast under ₹250']
      : hour >= 11 && hour < 16
        ? ['A light lunch', 'Lunch under ₹300, within 30 minutes', 'Fried rice, not too spicy']
        : hour >= 16 && hour < 19
          ? ['A quick evening snack under ₹200', 'Something spicy to snack on', 'A dessert under ₹150']
          : hour >= 19 && hour < 23
            ? ['Something spicy under ₹300, within 30 minutes', 'Dinner for two under ₹600', 'A dessert under ₹150']
            : ['A late snack, within 30 minutes', 'Something light and mild', 'A dessert under ₹150']
  const kind = weather?.kind
  const first = kind && kind !== 'mild' ? [FOR_WEATHER[kind], ...now.slice(0, 2)] : now
  return [...first, 'My usual']
}
