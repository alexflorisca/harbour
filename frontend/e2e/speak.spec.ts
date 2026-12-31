import { expect, test, type Page } from '@playwright/test'
import { choose, createNote } from './helpers'

/** A pretend speech model that hears `words`. The server sorts them for real. */
async function hear(page: Page, words: string, settings = {}) {
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), ...settings, transcription: true } })
  })
  await page.route('**/api/voice/warm*', (route) => route.fulfill({ status: 204 }))
  await page.route('**/api/voice/listen', (route) => route.fulfill({ json: { text: words, actions: [], planning: false, received: 1 } }))
  await page.goto('/home')
  // Once the settings say speech can be heard, the shortcut works.
  await expect(async () => {
    await page.keyboard.press('Alt+KeyR')
    await expect(page.getByRole('button', { name: 'Type instead' })).toBeVisible({ timeout: 500 })
  }).toPass()
  await expect(page.getByText(words)).toBeVisible()
}
const go = (page: Page) => page.keyboard.press('Enter')
const box = (page: Page) => page.getByLabel('What you want to add or do')

test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }))

test('what was said is sorted, checked and saved', async ({ page, request }) => {
  await hear(page, 'Remind me to water the ferns tomorrow. Add a note that the blue paint is in the shed.')
  await go(page)
  const review = page.getByRole('dialog')
  await expect(review.getByLabel('Edit')).toHaveCount(2)
  await expect(review.getByLabel('Save as').first()).toHaveAccessibleName('Save as: Task')
  await expect(review.getByLabel('Save as').last()).toHaveAccessibleName('Save as: Note')
  await review.getByRole('button', { name: /^Save( \d|$)/ }).click()
  await expect(page.getByText('Saved: 1 task, 1 note')).toBeVisible()
  expect(JSON.stringify(await (await request.get('/api/tasks')).json())).toContain('ater the ferns')
})

test('something taken for the wrong thing can be kept as another', async ({ page, request }) => {
  await hear(page, 'Remind me to be kinder to myself.')
  await go(page)
  const review = page.getByRole('dialog')
  await choose(page, review.getByLabel('Save as'), 'Journal')
  await review.getByRole('button', { name: /^Save( \d|$)/ }).click()
  await expect(page.getByText('Saved: journal')).toBeVisible()
  expect(JSON.stringify(await (await request.get('/api/tasks')).json())).not.toContain('kinder')
  expect(JSON.stringify(await (await request.get('/api/journal')).json())).toContain('kinder')
})

test('words are added to a note there already is, or another chosen from the list', async ({ page, request }) => {
  const garden = await createNote(request, 'Garden plans', 'Plant bulbs.')
  const shed = await createNote(request, 'Shed jobs', 'Mend the door.')
  await hear(page, 'Add that the fence needs painting to my garden note. Add a hook to my shed note.')
  await go(page)
  const review = page.getByRole('dialog')
  await expect(review.getByText('Add to “Garden plans”')).toBeVisible()
  await choose(page, review.getByLabel('Add to').last(), 'Garden plans')
  await review.getByRole('button', { name: /^Save( \d|$)/ }).click()
  await expect(page.getByText('Added to “Garden plans”')).toBeVisible()
  const text = async (id: string) => (await (await request.get(`/api/items/${id}`)).json()).body_html
  expect(await text(garden)).toBe('<p>Plant bulbs.</p><p>The fence needs painting</p><p>A hook</p>')
  expect(await text(shed)).toBe('<p>Mend the door.</p>')
})

test('a first name is the person written to most, and can be changed', async ({ page, request }) => {
  for (const name of ['Priya Lund', 'Priya Marsh']) await request.post('/api/contacts/own', { data: { name } })
  await hear(page, 'Remind me to call Priya tomorrow.')
  await go(page)
  const review = page.getByRole('dialog')
  // Neither is written to, so it asks.
  await expect(review.getByText('Which Priya?')).toBeVisible()
  await choose(page, review.getByLabel('Who “Priya” is'), 'Priya Marsh')
  await expect(review.getByLabel('Edit')).toHaveValue('Call Priya Marsh')
  await choose(page, review.getByLabel('Who “Priya” is'), 'Just “Priya”')
  await expect(review.getByLabel('Edit')).toHaveValue('Call Priya')
})

test('a question is handed to Ask', async ({ page }) => {
  const asked: string[] = []
  await page.route('**/api/ask', async (route) => {
    asked.push(route.request().postDataJSON().question)
    await route.fulfill({ status: 500, json: { detail: 'No AI here' } })
  })
  await hear(page, 'When does the car insurance renew?', { ask: 'claude' })
  await go(page)
  await expect(page).toHaveURL(/\/ask/)
  await expect.poll(() => asked).toEqual(['When does the car insurance renew?'])
})

test('going back to typing keeps what was heard, and speaking adds to what was typed', async ({ page }) => {
  await hear(page, 'Buy milk')
  await page.getByRole('button', { name: 'Type instead' }).click()
  await expect(box(page)).toHaveValue('Buy milk')
  await expect(box(page)).toBeFocused()
  await box(page).fill('Tomorrow')
  await page.getByRole('button', { name: 'Speak instead' }).click()
  await expect(page.getByText('Tomorrow Buy milk')).toBeVisible()
  // Escape leaves the microphone first, then the sheet.
  await page.keyboard.press('Escape')
  await expect(box(page)).toHaveValue('Tomorrow Buy milk')
  await page.keyboard.press('Escape')
  await expect(box(page)).toBeHidden()
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 780 }, hasTouch: true, isMobile: true })

  test('Quick add opens already listening, and the words can be checked before they go', async ({ page }) => {
    await hear(page, 'Buy milk')
    await page.getByRole('button', { name: 'Close' }).click()
    await page.getByRole('button', { name: 'New', exact: true }).tap()
    await page.getByRole('dialog', { name: 'New' }).getByRole('button', { name: 'Quick add' }).tap()
    await expect(page.getByRole('button', { name: 'Type instead' })).toBeVisible()
    await page.getByRole('button', { name: 'Stop' }).tap()
    await expect(box(page)).toHaveValue('Buy milk')
    await page.getByRole('button', { name: 'Go' }).tap()
    await page.getByRole('dialog').last().getByRole('button', { name: 'Save', exact: true }).tap()
    await expect(page.getByText('Saved: 1 task')).toBeVisible()
  })
})
