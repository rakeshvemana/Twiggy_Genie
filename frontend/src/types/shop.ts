/** Shapes of the shopping, order and chat API (see backend/app/schemas/). */

export const DIETS = { nonveg: 'Everything', eggetarian: 'Vegetarian and egg', veg: 'Vegetarian', jain: 'Jain' }
export const ALLERGENS = {
  dairy: 'Dairy',
  egg: 'Egg',
  gluten: 'Gluten',
  peanut: 'Peanut',
  shellfish: 'Shellfish',
  soy: 'Soy',
  tree_nut: 'Tree nuts',
}
export const CITIES = ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'] as const

export type Diet = keyof typeof DIETS
export type Allergen = keyof typeof ALLERGENS

export interface Profile {
  diet: Diet
  allergens: Allergen[]
  city: string
  address: string | null
  lat: number | null
  lng: number | null
  default_budget: number | null
}

export interface Account {
  id: string
  email: string | null
  profile: Profile
}

export interface LineItem {
  dish_id: string
  name: string
  quantity: number
  unit_price: number
  line_total: number
}

export interface CartLine extends LineItem {
  problems: string[]
}

export interface Cart {
  restaurant: { id: string; name: string; accepting_orders: boolean } | null
  items: CartLine[]
  total: number
  eta_minutes: number | null
  effective_budget: number | null
  over_budget: boolean
}

export type OrderStatus = 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED'

export interface Order {
  order_id: string
  status: OrderStatus
  restaurant_name: string
  items: LineItem[]
  total: number
  delivery_address: string
  placed_at: string
  estimated_delivery_at: string
  can_cancel: boolean
}

/** Separate decisions of the user. One never implies another. */
export type Step = 'budget_override' | 'order' | 'high_value'

export interface Pending {
  preview: {
    preview_id: string
    restaurant_name: string
    items: LineItem[]
    total: number
    delivery_address: string
    eta_minutes: number
    effective_budget: number | null
  }
  steps: Step[]
  next_step: Step
}

export interface SavedItem {
  kind: 'user' | 'genie' | 'tool' | 'order'
  text: string
  state: 'done' | 'refused' | null
  order_id: string | null
}

export interface Conversation {
  items: SavedItem[]
  pending: Pending | null
}

export type Action =
  | { type: 'message'; text: string }
  | { type: 'approve'; preview_id: string; kind: Step }
  | { type: 'dismiss' }

export type GenieEvent =
  | { type: 'text'; text: string; new?: boolean }
  | { type: 'tool'; label: string; state: 'running' | 'done' | 'refused' }
  | { type: 'cart'; cart: Cart }
  | { type: 'preview'; pending: Pending | null }
  | { type: 'order'; order_id: string }
  | { type: 'error'; code: string; message: string }
  | { type: 'usage' }
  | { type: 'done' }

export const NEW_PROFILE: Profile = {
  diet: 'nonveg',
  allergens: [],
  city: CITIES[0],
  address: null,
  lat: null,
  lng: null,
  default_budget: null,
}
