import { expect, it, vi } from 'vitest'
import type { ListItem, ListResult } from '@/api/types'
import { api } from './api'
import { everyRecipe } from './MealPlan'

it('gives every recipe to choose from, asking for no more at once than the server allows', async () => {
  const all = Array.from({ length: 450 }, (_, i) => ({ id: `r${i}` }) as ListItem)
  const list = vi.spyOn(api, 'list').mockImplementation(async ({ limit = 50, offset = 0 }) => {
    if (limit > 200) throw new Error('422')
    return { items: all.slice(offset, offset + limit) } as ListResult
  })
  expect((await everyRecipe()).items).toEqual(all)
  expect(list).toHaveBeenCalledTimes(3)
})
