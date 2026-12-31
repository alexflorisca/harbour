import { expect, test, type Page } from '@playwright/test'

// Every page, sheet and picker is moved through with the arrows.

const press = async (page: Page, ...keys: string[]) => {
  for (const key of keys) await page.keyboard.press(key)
}
const focused = (page: Page) => page.locator(':focus')

test('a grid of pictures goes the way it looks', async ({ page, request }) => {
  for (const name of ['Aft', 'Bow', 'Cleat', 'Deck', 'Ensign', 'Fender']) await request.post('/api/notebooks', { data: { name } })
  await page.setViewportSize({ width: 1000, height: 900 })
  await page.goto('/notebooks')
  const cards = page.locator('main [data-row]:visible')
  await expect(cards.first()).toBeVisible()
  await expect.poll(() => cards.count()).toBeGreaterThan(5)
  const box = async () => (await focused(page).boundingBox())!

  await press(page, 'ArrowDown')
  await expect(cards.first()).toBeFocused()
  const first = await box()
  await press(page, 'ArrowRight')
  const right = await box()
  expect(right.y).toBeCloseTo(first.y, -1)
  expect(right.x).toBeGreaterThan(first.x)
  await press(page, 'ArrowDown')
  const below = await box()
  expect(below.x).toBeCloseTo(right.x, -1)
  expect(below.y).toBeGreaterThan(right.y)
  await press(page, 'ArrowUp', 'ArrowLeft')
  await expect(cards.first()).toBeFocused()
})

test('notes shown as pictures are moved through before one is opened, and from the search box', async ({ page, request }) => {
  for (const title of ['Rigging', 'Rowlock']) await request.post('/api/items', { data: { title, body_html: '<p>Notes on it</p>' } })
  await page.goto('/?view=notes')
  await page.getByRole('button', { name: 'Show as icons' }).click()
  const tiles = page.locator('[data-page] [data-row]')
  await expect(tiles.first()).toBeVisible()
  await press(page, 'ArrowDown')
  await expect(tiles.first()).toBeFocused()
  await expect(page).not.toHaveURL(/item=/)
  await press(page, 'ArrowUp')
  await expect(page.getByPlaceholder(/^Search/)).toBeFocused()
  await press(page, 'ArrowDown', 'Enter')
  await expect(page).toHaveURL(/item=/)
  await page.goto('/?view=notes')
  await page.getByRole('button', { name: 'Show as a list' }).click()
})

test('tabs go along by ← and →', async ({ page }) => {
  await page.goto('/settings')
  const tab = (name: string) => page.getByRole('tab', { name })
  await tab('Appearance').focus()
  await press(page, 'ArrowRight')
  await expect(tab('Keyboard')).toBeFocused()
  await expect(tab('Keyboard')).toHaveAttribute('aria-selected', 'true')
  await press(page, 'ArrowLeft')
  await expect(tab('Appearance')).toHaveAttribute('aria-selected', 'true')
})

test('a day is chosen with the arrows, and the focus goes back to what opened the picker', async ({ page, request }) => {
  await request.post('/api/tasks', { data: { text: 'Grease winch', due: '2031-03-12', list: 'arrows' } })
  await page.goto('/tasks?list=arrows')
  const due = page.locator('main').getByRole('button', { name: /12 Mar/ })
  await due.click()
  await press(page, 'ArrowDown')
  await expect(focused(page)).toHaveAttribute('data-day', '2031-03-12')
  await press(page, 'ArrowDown', 'ArrowRight')
  await expect(focused(page)).toHaveAttribute('data-day', '2031-03-20')
  await press(page, 'PageDown')
  await expect(focused(page)).toHaveAttribute('data-day', '2031-04-20')
  await press(page, 'Escape')
  await expect(due).toBeFocused()
})

test('a picker opens on its search, ↓ goes into the list, and closing it goes back', async ({ page, request }) => {
  for (const title of ['Bean stew', 'Lemon tart'])
    await request.post('/api/items', { data: { title, body_html: '<p>Stir</p>', tags: ['recipe'] } })
  await page.goto('/meals')
  const days = page.locator('main [data-row]:visible')
  await expect(days.first()).toBeVisible()
  await press(page, 'ArrowDown', 'Enter')
  const box = page.getByPlaceholder('Find a recipe')
  await expect(box).toBeFocused()
  const recipes = page.getByRole('dialog').locator('[data-row]')
  await expect(recipes).toHaveCount(2)
  await press(page, 'ArrowDown')
  await expect(recipes.first()).toBeFocused()
  await press(page, 'ArrowUp')
  await expect(box).toBeFocused()
  await press(page, 'Escape')
  await expect(days.first()).toBeFocused()
})
