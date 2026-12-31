import { expect, test } from '@playwright/test'

// Making and changing something open the same popup, and what went wrong never covers its buttons.

test.use({ viewport: { width: 393, height: 851 }, hasTouch: true, isMobile: true })

test('a habit is changed in a popup, which stays with a way to try again when it can’t be saved', async ({ page, request }) => {
  const { id } = await (await request.post('/api/habits', { data: { name: 'Whittle' } })).json()
  await page.goto('/habits')
  await page.getByRole('button', { name: /^Whittle .*this week/ }).tap()
  await page.locator(`[data-habit="${id}"]`).getByRole('button', { name: 'Edit', exact: true }).tap()
  const form = page.getByRole('dialog', { name: 'Edit habit' })
  await form.getByRole('textbox', { name: 'Habit' }).fill('Whittle a spoon')

  await page.route(`**/api/habits/${id}`, (r) => r.fulfill({ status: 500, json: { detail: 'Not now.' } }))
  const save = form.getByRole('button', { name: 'Save' })
  await save.tap()
  const toast = page.locator('[data-sonner-toast]').first()
  await expect(toast).toBeVisible()
  const top = (await save.boundingBox())!.y
  await expect.poll(async () => { const b = (await toast.boundingBox())!; return b.y + b.height }).toBeLessThanOrEqual(top)

  await page.unroute(`**/api/habits/${id}`)
  await save.tap()
  await expect(form).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Whittle a spoon: done today' })).toBeVisible()
})

test('the + makes way while things are being chosen', async ({ page, request }) => {
  await request.post('/api/items', { data: { title: 'Rowlocks', body_html: '<p>Brass</p>' } })
  await page.goto('/?view=notes')
  const add = page.locator('[data-add-button]')
  await expect(add).toBeVisible()
  await page.getByTitle(/^Select items/).tap()
  await expect(add).toBeHidden()
  await page.getByTitle(/^(Select items|Done|Stop|Cancel)/).first().tap()
  await expect(add).toBeVisible()
})

test('tapping outside a form keeps what was typed, and two quick taps on its button add one', async ({ page, request }) => {
  await page.goto('/habits')
  await page.getByRole('button', { name: /^(New|Add) habit$/i }).first().tap()
  const form = page.getByRole('dialog', { name: 'New habit' })
  await form.getByRole('textbox', { name: 'Habit' }).fill('Oil the oars')
  await page.touchscreen.tap(200, 30)
  await page.waitForTimeout(400)
  await expect(form.getByRole('textbox', { name: 'Habit' })).toHaveValue('Oil the oars')

  await page.route('**/api/habits', async (r) => {
    if (r.request().method() === 'POST') await new Promise((done) => setTimeout(done, 300))
    await r.continue()
  })
  await form.getByRole('button', { name: 'Add habit' }).dblclick()
  await expect(form).toHaveCount(0)
  const habits = await (await request.get('/api/habits?since=2026-01-01')).json()
  expect(habits.filter((h: { name: string }) => h.name === 'Oil the oars')).toHaveLength(1)
})

test('a habit opens to its week and all the time since it was started', async ({ page, request }) => {
  const { id } = await (await request.post('/api/habits', { data: { name: 'Splice a rope' } })).json()
  const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10)
  for (const days of [21, 20, 7]) await request.put(`/api/habits/${id}/days/${ago(days)}`)
  await page.goto('/habits')
  const habit = page.locator(`[data-habit="${id}"]`)
  const row = habit.locator('button[aria-expanded]')
  await expect(row).toHaveAttribute('aria-expanded', 'false')
  await row.tap()
  await expect(row).toHaveAttribute('aria-expanded', 'true')
  const weeks = habit.getByRole('slider', { name: 'Weeks since it was started' })
  await expect(weeks).toHaveAttribute('aria-valuemax', '4')
  // A finger is wider than a square: just under the third one still picks it.
  const box = (await weeks.boundingBox())!
  await weeks.tap({ position: { x: (box.width * 2.5) / 26, y: box.height - 2 } })
  await expect(habit.getByText(/^1 of 7, week of /)).toBeVisible()
  await habit.getByText(/^Done 3 times/).tap()
  await expect(habit.getByText(/^1 of 7, week of /)).toHaveCount(0)
  await expect(habit.getByText(/^Done 3 times since /)).toBeVisible()
})
