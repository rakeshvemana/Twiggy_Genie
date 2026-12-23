/** The weather in a city, to suggest food for it, from Open-Meteo (no key, CC BY 4.0).
 *
 * The browser asks, not our server: Open-Meteo counts requests per address, and a free host shares
 * its address with other apps that use the limit up. Only the city centre is sent.
 */

export interface Weather {
  kind: 'rain' | 'hot' | 'cold' | 'mild'
  temperature: number
}

const CENTRES: Record<string, [latitude: number, longitude: number]> = {
  Bengaluru: [12.97, 77.59],
  Mumbai: [19.08, 72.88],
  Delhi: [28.61, 77.21],
  Hyderabad: [17.39, 78.49],
  Chennai: [13.08, 80.27],
  Pune: [18.52, 73.86],
}
const HOT = 32
const COLD = 18

/** WMO weather codes: drizzle, rain, showers and thunderstorms. */
const isRain = (code: number) => (code >= 51 && code <= 67) || (code >= 80 && code <= 82) || code >= 95

/** Null when it is unknown: the weather only makes the greeting nicer. */
export async function weatherIn(city: string): Promise<Weather | null> {
  const centre = CENTRES[city]
  if (!centre) return null
  try {
    const response = await fetch(
      `https://api.open-meteo.com/v1/forecast?latitude=${centre[0]}&longitude=${centre[1]}&current=temperature_2m,weather_code`,
      { signal: AbortSignal.timeout(5000), referrerPolicy: 'no-referrer' },
    )
    if (!response.ok) return null
    const { current } = (await response.json()) as { current?: { temperature_2m?: number; weather_code?: number } }
    const degrees = current?.temperature_2m
    const code = current?.weather_code
    if (typeof degrees !== 'number' || typeof code !== 'number') return null
    const kind = isRain(code) ? 'rain' : degrees >= HOT ? 'hot' : degrees <= COLD ? 'cold' : 'mild'
    return { kind, temperature: Math.round(degrees) }
  } catch {
    return null
  }
}
