import { expect, it } from 'vitest'
import { ideasFor } from './ideas'

it('suggests something for every hour, and changes through the day', () => {
  const day = Array.from({ length: 24 }, (_, hour) => ideasFor(hour))
  expect(day.every((ideas) => ideas.length === 4 && ideas.at(-1) === 'My usual')).toBe(true)
  expect(new Set(day.map((ideas) => ideas[0])).size).toBe(5)
  expect(day[8]?.[0]).toMatch(/breakfast/)
  expect(day[20]?.[1]).toMatch(/Dinner/)
})
