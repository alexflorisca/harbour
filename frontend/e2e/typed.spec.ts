import { expect, test, type Page } from '@playwright/test'
import { createNote } from './helpers'

/** Opens AI add. `actions` stand in for what the AI makes of what is typed; they are checked and saved for real. */
async function open(page: Page, answer: object) {
  await page.route('**/api/typed/plan', (route) =>
    route.fulfill({ json: { text: '', actions: [], question: false, kinds: [{ kind: 'task', label: 'Task' }, { kind: 'note', label: 'Note' }], notes: [], ...answer } }),
  )
  await page.goto('/home')
  await expect(async () => {
    await page.keyboard.press('Alt+KeyA')
    await expect(page.getByLabel('What you want to add or do')).toBeFocused({ timeout: 500 })
  }).toPass()
}
const box = (page: Page) => page.getByLabel('What you want to add or do').last() // One that is closing can still be on its way out.

const press = async (page: Page, ...keys: string[]) => {
  for (const key of keys) await page.keyboard.press(key)
}

test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }))

test('what is typed is checked, then saved to the note it was meant for', async ({ page, request }) => {
  const films = await createNote(request, 'Films', 'Alien')
  const into = { id: films, title: 'Films' }
  await open(page, { actions: [{ type: 'note', text: 'Space Jam', into, options: [into], detail: 'Adds to “Films”' }] })
  await page.keyboard.type('add space jam to my list of films to watch')
  await page.keyboard.press('Enter')
  const review = page.getByRole('dialog').last()
  await expect(review.getByText('Add to “Films”')).toBeVisible()
  // The wording can be changed and read again, without typing it all again.
  await review.getByRole('button', { name: /space jam/ }).click()
  await expect(box(page)).toHaveValue('add space jam to my list of films to watch')
  await page.keyboard.press('Enter')
  await review.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Added to “Films”')).toBeVisible()
  expect((await (await request.get(`/api/items/${films}`)).json()).body_html).toBe('<p>Alien</p><p>Space Jam</p>')
  // Saved, so the next one starts empty.
  await page.keyboard.press('Alt+KeyA')
  await expect(box(page)).toHaveValue('')
})

test('it opens empty every time, and offers what was never saved', async ({ page }) => {
  await open(page, { actions: [{ type: 'task', text: 'Buy milk', due: null, repeat: null, list: null, priority: 0 }], by_rules: 'No AI is set up.' })
  const carryOn = page.getByRole('button', { name: 'Carry on with what you typed before' })
  await expect(carryOn).toBeHidden()
  await page.keyboard.type('buy milk')
  await page.keyboard.press('Escape')
  await expect(box(page)).toBeHidden()
  await page.keyboard.press('Alt+KeyA')
  await expect(box(page)).toHaveValue('')
  await press(page, 'ArrowDown', 'Enter')
  await expect(box(page)).toHaveValue('buy milk')
  await expect(box(page)).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.getByText('No AI is set up.')).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(page.getByText('Saved: 1 task')).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.keyboard.press('Alt+KeyA')
  await expect(box(page)).toHaveValue('')
  await expect(carryOn).toBeHidden()
})

test('what was found is checked and saved with the keys alone', async ({ page, request }) => {
  const films = await createNote(request, 'Films to see', 'Alien')
  const into = { id: films, title: 'Films to see' }
  await open(page, {
    actions: [
      { type: 'note', text: 'Space Jam', into, options: [into] },
      { type: 'task', text: 'Buy popcorn', due: null, repeat: null, list: null, priority: 0 },
    ],
  })
  await page.keyboard.type('add space jam to my films and buy popcorn')
  await page.keyboard.press('Enter')
  const sheet = page.getByRole('dialog').last()
  const part = (name: string | RegExp) => sheet.getByRole('button', { name, exact: true })
  const [words, tick] = [sheet.getByLabel('Edit'), sheet.getByRole('checkbox')]
  await expect(part('Save 2 items')).toBeFocused()

  await press(page, 'ArrowLeft')
  await expect(part('Cancel')).toBeFocused()
  await press(page, 'ArrowUp')
  await expect(part('Save as: Task')).toBeFocused()
  await press(page, 'ArrowDown')
  await expect(part('Save 2 items')).toBeFocused()
  await press(page, 'ArrowUp', 'ArrowUp', 'ArrowUp')
  await expect(part('Save as: Note')).toBeFocused()
  await press(page, 'ArrowRight')
  await expect(part('Add to: Films to see')).toBeFocused()
  // In a menu Enter picks from it, and saves nothing.
  await press(page, 'Enter', 'ArrowUp', 'Enter')
  await expect(part('Add to: New note')).toBeFocused()
  await press(page, 'Enter', 'ArrowDown', 'Enter')
  await expect(part('Add to: Films to see')).toBeFocused()

  // In the words the arrows move the cursor, and leave from the ends.
  await press(page, 'ArrowUp')
  await expect(words.first()).toBeFocused()
  await press(page, 'Home', 'ArrowRight')
  await expect(words.first()).toBeFocused()
  await press(page, 'Home', 'ArrowLeft')
  await expect(tick.first()).toBeFocused()
  await press(page, 'ArrowDown', 'ArrowDown')
  await expect(tick.last()).toBeFocused()
  await press(page, 'Space')
  await expect(tick.last()).not.toBeChecked()
  await press(page, 'ArrowUp', 'ArrowUp', 'ArrowRight')
  await expect(words.first()).toBeFocused()
  await press(page, 'End')
  await page.keyboard.type(' (1996)')
  await press(page, 'Enter')
  await expect(page.getByText('Added to “Films to see”')).toBeVisible()
  expect((await (await request.get(`/api/items/${films}`)).json()).body_html).toBe('<p>Alien</p><p>Space Jam (1996)</p>')
  const tasks = await (await request.get('/api/tasks')).json()
  expect(JSON.stringify(tasks)).not.toContain('Buy popcorn')
})

test('something with more to do opens once it is saved', async ({ page }) => {
  const day = new Date(Date.now() + 5 * 864e5).toISOString().slice(0, 10)
  await open(page, { actions: [{ type: 'module', kind: 'trip', label: 'Trip', text: 'Lisbon', day, last: day }] })
  await page.keyboard.type('lisbon on saturday')
  await page.keyboard.press('Enter')
  await page.getByRole('dialog').last().getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page).toHaveURL(/\/trips\/[0-9a-f]{32}$/)
})

test('it is in the phone’s + sheet', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 780 })
  await page.goto('/home')
  await page.getByRole('button', { name: 'New', exact: true }).click()
  await page.getByRole('dialog', { name: 'New' }).getByRole('button', { name: 'AI add' }).click()
  await expect(box(page)).toBeVisible()
})
