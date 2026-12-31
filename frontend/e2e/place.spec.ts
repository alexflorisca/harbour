import { expect, test } from '@playwright/test'
import { createNote } from './helpers'

// Coming back to a page finds it where it was left, and pages hold still as they load.

test.use({ viewport: { width: 393, height: 851 }, hasTouch: true, isMobile: true })

test('going back to a list shows it where it was left', async ({ page, request }) => {
  for (let i = 1; i <= 30; i++) await createNote(request, `Knot ${i}`, 'Over, under and through')
  await page.goto('/?view=notes')
  const notes = page.getByRole('button', { name: /Knot \d+/ })
  await expect(notes.first()).toBeInViewport()
  const first = (await notes.first().textContent())!
  await page.mouse.move(200, 500)
  await page.mouse.wheel(0, 900)
  await expect(notes.filter({ hasText: first })).not.toBeInViewport()
  await page.waitForTimeout(300)
  // Whichever note is in the middle of the screen.
  const name = await page.evaluate(
    () => /Knot \d+/.exec(document.elementFromPoint(196, 450)!.closest('[role=button], button')!.textContent!)![0],
  )
  const note = page.getByText(name, { exact: true })
  const before = (await note.boundingBox())!.y
  await note.tap()
  await expect(page).toHaveURL(/item=/)
  await page.goBack()
  await expect.poll(async () => Math.round((await note.boundingBox({ timeout: 500 }).catch(() => null))?.y ?? -1)).toBe(Math.round(before))

  // A page opened afresh still starts at its top.
  await page.goto('/?view=notes')
  await expect(notes.filter({ hasText: first })).toBeInViewport()
})

test('a day opened from the calendar goes back to where it was opened', async ({ page }) => {
  await page.goto('/home')
  await page.goto('/calendar')
  await page.getByRole('tab', { name: 'Week' }).tap()
  await page
    .getByRole('main')
    .getByRole('button', { name: /, open$|, \d+ things?$/ })
    .nth(2)
    .tap()
  await expect(page.getByRole('tab', { name: 'Day' })).toHaveAttribute('aria-selected', 'true')
  await page.goBack()
  await expect(page.getByRole('tab', { name: 'Week' })).toHaveAttribute('aria-selected', 'true')
  await page.goForward()
  await expect(page.getByRole('tab', { name: 'Day' })).toHaveAttribute('aria-selected', 'true')
})

test('the box to add a task doesn’t move as the page loads', async ({ page, request }) => {
  await request.post('/api/tasks', { data: { title: 'Oil the winch today #boat' } })
  // The lists and what's done come well after the tasks themselves.
  await page.route(/\/api\/tasks\/lists|\/api\/tasks\?.*done=true/, async (r) => {
    await new Promise((go) => setTimeout(go, 600))
    await r.continue()
  })
  await page.goto('/tasks')
  const box = page.getByPlaceholder('New task, like “post parcel fri”')
  await box.waitFor()
  const first = (await box.boundingBox())!.y
  await page.waitForTimeout(900)
  expect((await box.boundingBox())!.y).toBeCloseTo(first, 0)
})
