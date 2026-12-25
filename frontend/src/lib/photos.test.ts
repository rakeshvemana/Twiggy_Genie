import { expect, it } from 'vitest'
import { cuisineDish, dishesIn, dishPhoto } from './photos'

it('finds the photo of a dish whatever its size', () => {
  expect(dishPhoto('Masala Dosa')).toMatch(/masala-dosa/)
  expect(dishPhoto('Masala Dosa (Large)')).toBe(dishPhoto('Masala Dosa'))
  expect(dishPhoto('Fish Fry (Coastal) (Combo)')).toBe(dishPhoto('Fish Fry'))
  expect(dishPhoto('Something New')).toBeUndefined()
})

it('has a photo for every cuisine', () => {
  const cuisines = ['Biryani', 'Chinese', 'Desserts', 'Healthy', 'North Indian', 'Seafood', 'South Indian', 'Street Food']
  expect(cuisines.filter((cuisine) => !dishPhoto(cuisineDish(cuisine)))).toEqual([])
})

it('lists the dishes a message names, once each and in order', () => {
  expect(dishesIn('Try the **Mysore Masala Dosa** or pani puri. The Mysore Masala Dosa is ₹272.')).toEqual([
    'Mysore Masala Dosa',
    'pani puri',
  ])
  expect(dishesIn('What would you like?')).toEqual([])
})
