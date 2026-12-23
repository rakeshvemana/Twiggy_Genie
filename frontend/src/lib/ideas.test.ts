import { expect, it } from 'vitest'
import { ideasFor, weatherLine } from './ideas'

it('suggests something for every hour, and changes through the day', () => {
  const day = Array.from({ length: 24 }, (_, hour) => ideasFor(hour))
  expect(day.every((ideas) => ideas.length === 4 && ideas.at(-1) === 'My usual')).toBe(true)
  expect(new Set(day.map((ideas) => ideas[0])).size).toBe(5)
  expect(day[8]?.[0]).toMatch(/breakfast/)
  expect(day[20]?.[1]).toMatch(/Dinner/)
})

it('puts the weather first, and leaves it out when it is mild or unknown', () => {
  expect(ideasFor(20, { kind: 'rain', temperature: 24 })[0]).toMatch(/rain/)
  expect(ideasFor(20, { kind: 'rain', temperature: 24 })).toHaveLength(4)
  expect(ideasFor(20, { kind: 'mild', temperature: 24 })).toEqual(ideasFor(20))
  expect(ideasFor(20, { kind: null, temperature: null })).toEqual(ideasFor(20))
  expect(weatherLine({ kind: 'rain', temperature: 24 }, 'Pune')).toBe('24° and raining in Pune right now')
  expect(weatherLine({ kind: 'hot', temperature: 36 }, 'Delhi')).toBe('36° in Delhi right now')
  expect(weatherLine({ kind: null, temperature: null }, 'Pune')).toBeNull()
})
