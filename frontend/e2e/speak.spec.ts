import { expect, test, type Page } from '@playwright/test'
import { choose, createNote } from './helpers'

/** A pretend speech model that hears `words`. The server sorts them for real. */
async function hear(page: Page, words: string, settings = {}) {
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), ...settings, transcription: true } })
  })
  await page.route('**/api/voice/warm*', (route) => route.fulfill({ status: 204 }))
  await page.route('**/api/voice/listen', async (route) => {
    const final = /name="final"\r\n\r\ntrue/.test(route.request().postDataBuffer()!.toString('latin1'))
    if (!final) return route.fulfill({ json: { text: words, actions: [], planning: false, received: 1 } })
    const planned = await page.request.post('/api/voice/plan', { data: { text: words } })
    await route.fulfill({ json: { ...(await planned.json()), text: words, planning: false, received: 1 } })
  })
  await page.goto('/home')
  // Once the settings say speech can be heard, the shortcut works.
  await expect(async () => {
    await page.keyboard.press('Alt+KeyR')
    await expect(page.getByRole('button', { name: 'Done', exact: true })).toBeVisible({ timeout: 500 })
  }).toPass()
  await expect(page.getByText(words)).toBeVisible()
  await page.getByRole('button', { name: 'Done', exact: true }).click()
}

test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }))

test('what was said is sorted, checked and saved', async ({ page, request }) => {
  await hear(page, 'Remind me to water the ferns tomorrow. Add a note that the blue paint is in the shed.')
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
  await expect(page).toHaveURL(/\/ask/)
  await expect.poll(() => asked).toEqual(['When does the car insurance renew?'])
})
