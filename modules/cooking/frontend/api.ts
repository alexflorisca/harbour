import { api as core, json, query, request, type Item } from '@/api'

export interface MealEntry {
  id: string
  day: string
  item_id: string
  /** Multiplies the recipe's amounts, as the servings control in the recipe does. */
  scale: number
  title: string
  image: string | null
  /** How many the recipe as written serves, if it says. */
  servings: number | null
}

declare module '@/api' {
  interface Capabilities {
    recipes_notebook: string | null
  }
  interface Brief {
    meals: MealEntry[]
  }
  interface ClipResult {
    recipe: boolean
  }
}

export const api = {
  ...core,
  newRecipe: () => request<Item>('/api/recipes', { method: 'POST' }),
  makeRecipe: (id: string) => request<Item>(`/api/items/${id}/recipe`, { method: 'POST' }),
  mealPlan: (start?: string) => request<{ start: string; entries: MealEntry[] }>(`/api/meal-plan${query({ start })}`),
  addMeal: (day: string, item_id: string, scale = 1) => request<MealEntry>('/api/meal-plan', json('POST', { day, item_id, scale })),
  updateMeal: (id: string, changes: { day?: string; scale?: number }) => request<void>(`/api/meal-plan/${id}`, json('PATCH', changes)),
  removeMeal: (id: string) => request<void>(`/api/meal-plan/${id}`, { method: 'DELETE' }),
  /** Puts what these days' meals need on the shopping list in Tasks. `note` is an earlier list with lines still in it. */
  shoppingList: (start: string, days = 7) =>
    request<{ list: string; added: number; note: string | null }>('/api/meal-plan/shopping-list', json('POST', { start, days })),
}
