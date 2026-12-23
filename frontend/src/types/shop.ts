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
  /** Number of the friend who added it to a group order. */
  guest: number | null
}

export interface MenuDish {
  id: string
  name: string
  price: number
  spice_level: number
  allergens: string[]
  allowed: boolean
  problems: string[]
}

export interface Menu {
  restaurant: { id: string; name: string }
  dishes: MenuDish[]
}

export interface RestaurantOption {
  id: string
  name: string
  cuisine: string
  rating: number
}

export interface Weather {
  kind: 'rain' | 'hot' | 'cold' | 'mild' | null
  temperature: number | null
}

export interface Group {
  id: string
  restaurant_id: string
  restaurant_name: string
  locked: boolean
  guests: { id: string; number: number; name: string; items: LineItem[]; total: number }[]
}

export interface GroupInfo {
  restaurant_name: string
  city: string
  cuisine: string
  state: 'open' | 'locked' | 'expired' | 'ordered'
  order_status: OrderStatus | null
}

export interface GuestView extends GroupInfo {
  name: string
  items: LineItem[]
  total: number
}

export interface CartLine extends LineItem {
  allergens: string[]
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

export const STATUS_TEXT: Record<OrderStatus, string> = {
  PLACED: 'Order placed',
  ACCEPTED: 'Accepted by the restaurant',
  PREPARING: 'Being prepared',
  OUT_FOR_DELIVERY: 'On its way',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
}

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

export interface Preview {
  preview_id: string
  restaurant_name: string
  items: LineItem[]
  total: number
  delivery_address: string
  eta_minutes: number
  effective_budget: number | null
}

/** A preview the web app asked for itself, with the id that places it. */
export interface OwnPreview extends Preview {
  confirmation_id: string
  needs_budget_override: boolean
  needs_high_value_confirmation: boolean
}

export interface Pending {
  preview: Preview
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
