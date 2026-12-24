import { afterEach, expect, it, vi } from 'vitest'
import { weatherIn } from './weather'

const answer = (body: unknown, status = 200) =>
  vi.stubGlobal('fetch', vi.fn(() => Promise.resolve(Response.json(body, { status }))))
const now = (degrees: number, code: number) => ({ current: { temperature_2m: degrees, weather_code: code } })

afterEach(() => vi.unstubAllGlobals())

it.each([
  [24.4, 63, 'rain'],
  [35, 95, 'rain'],
  [32, 0, 'hot'],
  [18, 3, 'cold'],
  [25, 71, 'mild'],
])('reads %s degrees with code %s as %s', async (degrees, code, kind) => {
  answer(now(degrees, code))
  expect(await weatherIn('Pune')).toEqual({ kind, temperature: Math.round(degrees) })
})

it('is unknown when the service refuses, fails or answers nonsense', async () => {
  answer({ error: true, reason: 'Daily API request limit exceeded.' }, 429)
  expect(await weatherIn('Pune')).toBeNull()
  answer({ error: true })
  expect(await weatherIn('Pune')).toBeNull()
  vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('offline'))))
  expect(await weatherIn('Pune')).toBeNull()
})
