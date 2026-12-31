import { expect, test } from '@playwright/test'
import { choose, createNote } from './helpers'

// The app's own drop-downs, which stand in for the browser's.

test('a list is put in another order, and the menu shows which', async ({ page, request }) => {
  await createNote(request, 'Zinnia', 'Sow in May.')
  await createNote(request, 'Aster', 'Sow in April.')
  await page.goto('/?view=notes')
  const titles = page.getByText(/^(Aster|Zinnia)$/)
  await choose(page, page.getByRole('button', { name: /^Sort:/ }), 'Title')
  await expect(titles.first()).toHaveText('Aster')
  await page.getByRole('button', { name: 'Sort: Title' }).click()
  await expect(page.getByRole('menuitemradio', { name: 'Title' })).toBeFocused()
  await page.keyboard.press('o')
  await expect(page.getByRole('menuitemradio', { name: 'Oldest first' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('menu')).toHaveCount(0)
})

test('a task’s repeat and priority are picked over its sheet, which stays open', async ({ page, request }) => {
  await request.post('/api/tasks', { data: { text: 'Oil the rowlocks', due: '2030-01-01' } })
  await page.goto('/tasks')
  await page.getByText('Oil the rowlocks').click()
  const sheet = page.getByRole('dialog')
  await choose(page, sheet.getByRole('button', { name: /^Priority/ }), 'Priority 2')
  await expect(sheet.getByRole('button', { name: 'Priority: Priority 2' })).toBeVisible()
  await sheet.getByRole('button', { name: /^Repeat/ }).click()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('menu')).toHaveCount(0)
  await expect(sheet).toBeVisible()
})

test.describe('with a finger', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 800 } })

  test('the whole of a chip on an open task is its button', async ({ page }) => {
    const text = `Chip ${Date.now()}`
    await page.request.post('/api/tasks', { data: { text } })
    await page.goto('/tasks')
    await page.getByText(text).tap()
    const sheet = page.getByRole('dialog', { name: text })
    // Just inside the end of the chip, not on its words.
    await sheet.getByRole('button', { name: 'Add date' }).tap({ position: { x: 5, y: 5 } })
    await expect(page.getByRole('dialog', { name: 'Choose a date' })).toBeVisible()
    expect((await sheet.getByRole('button', { name: 'Repeat: Doesn’t repeat' }).boundingBox())!.height).toBeGreaterThan(30)
  })

  test('the search key puts the keyboard away', async ({ page }) => {
    await page.goto('/meals')
    await page
      .getByRole('button', { name: /^Add a recipe for/ })
      .filter({ visible: true })
      .first()
      .tap()
    const box = page.getByPlaceholder('Find a recipe')
    await box.fill('soup')
    await box.press('Enter')
    await expect(box).not.toBeFocused()
    await expect(box).toHaveValue('soup')
  })
})
