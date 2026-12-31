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

test('closing it keeps what was typed, and why the AI didn’t read it is said', async ({ page }) => {
  await open(page, { actions: [{ type: 'task', text: 'Buy milk', due: null, repeat: null, list: null, priority: 0 }], by_rules: 'No AI is set up.' })
  await page.keyboard.type('buy milk')
  await page.keyboard.press('Escape')
  await expect(box(page)).toBeHidden()
  await page.keyboard.press('Alt+KeyA')
  await expect(box(page)).toHaveValue('buy milk')
  await page.keyboard.press('Enter')
  await expect(page.getByText('No AI is set up.')).toBeVisible()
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
