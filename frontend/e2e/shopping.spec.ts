import { expect, test } from '@playwright/test'

test.use({ viewport: { width: 412, height: 915 }, hasTouch: true, isMobile: true })

test('the shopping list takes several things at once, and holds each once', async ({ page, request }) => {
  await page.goto('/shopping')
  await expect(page.getByText('Nothing to buy')).toBeVisible()

  const box = page.getByPlaceholder(/^Add things to buy/)
  await box.fill('milk, fish and chips, onions')
  await box.press('Enter')
  for (const thing of ['milk', 'fish and chips', 'onions']) await expect(page.getByRole('button', { name: thing, exact: true })).toBeVisible()
  await box.fill('onion')
  await box.press('Enter')
  await expect(page.getByText('onions is already on the list')).toBeVisible()
  await expect(page.getByRole('button', { name: /^onions?$/ })).toHaveCount(1)
  for (const [amount, total] of [['3 onions', '3 onions'], ['an onion', '4 onions']]) {
    await box.fill(amount)
    await box.press('Enter')
    await expect(page.getByText(`Now ${total}`)).toBeVisible()
    await expect(page.getByRole('button', { name: total, exact: true })).toBeVisible()
  }
  await expect(page.getByRole('button', { name: /onion/ })).toHaveCount(1)

  // From the box for any task, and out of the way of the other tasks.
  await page.goto('/tasks')
  await page.getByPlaceholder(/^New task/).fill('shopping-eggs')
  await page.getByPlaceholder(/^New task/).press('Enter')
  await expect(page.getByRole('button', { name: /Shopping\s*4/ })).toBeVisible()
  await expect(page.getByRole('button', { name: 'eggs', exact: true })).toHaveCount(0)
  await page.getByRole('link', { name: 'Shopping' }).click()

  await page.getByRole('button', { name: 'Mark done' }).first().click()
  await expect.poll(async () => (await (await request.get('/api/tasks?list=Shopping')).json()).length).toBe(3)
  for (const t of await (await request.get('/api/tasks?list=Shopping')).json()) await request.delete(`/api/tasks/${t.id}`)
  await request.post('/api/tasks/clear-done')
})

test('the shopping list is a part of Cooking, and under Life in the sidebar', async ({ page, request }) => {
  const recipe = await (await request.post('/api/recipes')).json()
  await request.patch(`/api/items/${recipe.id}`, { data: { title: 'Onion soup' } })
  const meal = await (await request.post('/api/meal-plan', { data: { day: new Date().toISOString().slice(0, 10), item_id: recipe.id } })).json()
  await page.setViewportSize({ width: 1280, height: 860 })
  await page.goto('/meals')
  const title = page.getByRole('heading', { level: 1 })
  await expect(title).toHaveText('Meal plan')

  await page.getByRole('tab', { name: 'Shopping list' }).click()
  await expect(page).toHaveURL(/\/shopping$/)
  await expect(title).toHaveText('Shopping list')
  await expect(page.getByPlaceholder(/^Add things to buy/)).toBeVisible()

  await page.getByRole('tab', { name: 'Recipes' }).click()
  await expect(title).toHaveText('Recipes')
  await expect(page.getByRole('button', { name: 'Onion soup' })).toBeVisible()

  await request.delete(`/api/meal-plan/${meal.id}`)
  await request.delete(`/api/items/${recipe.id}`)
})

test('the list is in the order of a shop, ticks go at once, and the + is out of the way while typing', async ({ page, request }) => {
  for (const text of ['ground cumin', 'milk', '3 onions', 'paprika', 'carrots', 'oat milk'])
    await request.post('/api/tasks', { data: { text, list: 'Shopping' } })
  await page.goto('/shopping')
  const rows = page.getByRole('button', { name: /^(ground cumin|milk|3 onions|paprika|carrots|oat milk)$/ })
  await expect(rows).toHaveText(['carrots', '3 onions', 'milk', 'oat milk', 'ground cumin', 'paprika'])
  await expect(page.getByRole('heading', { level: 2, name: 'Herbs and spices' })).toBeVisible()

  const plus = page.getByRole('button', { name: 'New item' })
  await expect(plus).toBeVisible()
  await page.getByPlaceholder(/^Add things to buy/).focus()
  await expect(plus).toBeHidden()
  await page.getByPlaceholder(/^Add things to buy/).blur()
  await expect(plus).toBeVisible()

  // Gone by the next frame, whatever the server takes, and so is a heading with nothing left under it.
  await page.route('**/api/tasks/*', async (route) => {
    await new Promise((done) => setTimeout(done, 1000))
    await route.continue()
  })
  const left = await page.evaluate(async () => {
    const ticks = () => [...document.querySelectorAll<HTMLElement>('[aria-label="Mark done"]')]
    const before = ticks().length
    ticks()[2].click()
    await new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
    return before - ticks().length
  })
  expect(left).toBe(1)
  await expect(rows).toHaveText(['carrots', '3 onions', 'oat milk', 'ground cumin', 'paprika'])
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(rows).toHaveText(['carrots', '3 onions', 'milk', 'oat milk', 'ground cumin', 'paprika'])
  await page.waitForTimeout(2500) // Both are saved, and the list has been read again.
  await expect(rows).toHaveText(['carrots', '3 onions', 'milk', 'oat milk', 'ground cumin', 'paprika'])

  for (const t of await (await request.get('/api/tasks?list=Shopping')).json()) await request.delete(`/api/tasks/${t.id}`)
})

test('amounts are metric, or imperial for who prefers it', async ({ page, request }) => {
  const recipe = await (await request.post('/api/recipes')).json()
  await request.patch(`/api/items/${recipe.id}`, {
    data: { title: 'Rice', body_html: '<p><strong>Serves</strong> 4</p><h2>Ingredients</h2><ul><li><p>1 cup basmati rice</p></li></ul>' },
  })
  const day = new Date().toISOString().slice(0, 10)
  const meal = await (await request.post('/api/meal-plan', { data: { day, item_id: recipe.id } })).json()
  await request.post('/api/meal-plan/shopping-list', { data: { start: day, days: 1 } })
  await page.goto('/shopping')
  await expect(page.getByRole('button', { name: '190 g basmati rice' })).toBeVisible()

  await page.goto('/settings?tab=appearance')
  await page.getByRole('tab', { name: /^Imperial/ }).click()
  await expect(page.getByRole('tab', { name: /^Imperial/ })).toHaveAttribute('aria-selected', 'true')
  await expect.poll(async () => (await (await request.get('/api/settings')).json()).units).toBe('imperial')
  await page.goto('/shopping')
  await expect(page.getByRole('button', { name: /(oz|cups?) basmati rice/ })).toBeVisible()

  await request.put('/api/settings/units', { data: { units: 'metric' } })
  for (const t of await (await request.get('/api/tasks?list=Shopping')).json()) await request.delete(`/api/tasks/${t.id}`)
  await request.delete(`/api/meal-plan/${meal.id}`)
  await request.delete(`/api/items/${recipe.id}`)
})

test('a food shop is one thing done on Tasks, not one for each thing bought', async ({ page, request }) => {
  await request.post('/api/tasks/clear-done')
  for (let i = 0; i < 6; i++) {
    const t = await (await request.post('/api/tasks', { data: { text: `Food ${i}`, list: 'Shopping' } })).json()
    await request.patch(`/api/tasks/${t.id}`, { data: { done: true } })
  }
  await page.goto('/tasks')
  await expect(page.getByText(/Food shop done\.$/)).toBeVisible()
  await expect(page.getByText(/6 done/)).toHaveCount(0)
  if (process.env.SHOTS) {
    await page.waitForTimeout(1000)
    await page.screenshot({ path: `${process.env.SHOTS}/food-shop.png` })
  }
  await request.post('/api/tasks/clear-done')
})
