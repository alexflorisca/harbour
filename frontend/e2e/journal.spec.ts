import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { pretendSpeech } from './helpers'

const SECRET = 'Told nobody about the marzipan'
const id = (n: number) => String(n).repeat(32)

test.beforeEach(async ({ request }) => {
  for (const e of (await (await request.get('/api/journal')).json()).entries) await request.delete(`/api/journal/${e.id}`)
})

const write = (request: APIRequestContext, n: number, text: string) =>
  request.post('/api/journal', { data: { id: id(n), day: `2026-11-0${n}`, text, written_at: `2026-11-0${n}T20:00:00Z` } })

/** As when the phone is locked or another app is opened. */
async function goOutOfView(page: Page) {
  await page.evaluate(() => {
    Object.defineProperty(document, 'visibilityState', { value: 'hidden', configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
    Object.defineProperty(document, 'visibilityState', { value: 'visible', configurable: true })
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

test('the journal starts hidden, then stays shown or hidden as it was left', async ({ page, request }) => {
  await write(request, 1, SECRET)
  await page.goto('/journal')
  const hidden = page.getByText('Your journal is hidden')
  await expect(hidden).toBeVisible()
  await expect(page.getByText(SECRET)).toHaveCount(0)

  const show = page.getByRole('main').getByRole('button', { name: 'Show journal' }).first()
  await show.click()
  await expect(page.getByText(SECRET)).toBeVisible()

  const sidebar = page.getByRole('complementary')
  const leaveAndComeBack = async () => {
    await sidebar.getByRole('button', { name: 'Habits', exact: true }).click()
    await expect(page).toHaveURL(/habits/)
    await sidebar.getByRole('button', { name: 'Journal', exact: true }).click()
    await expect(page).toHaveURL(/journal/)
  }
  await goOutOfView(page)
  await expect(page.getByText(SECRET)).toBeVisible()
  await leaveAndComeBack()
  await expect(page.getByText(SECRET)).toBeVisible()
  await page.reload()
  await expect(page.getByText(SECRET)).toBeVisible()

  await page.getByRole('button', { name: 'Hide journal' }).click()
  await expect(page.getByText(SECRET)).toHaveCount(0)
  await leaveAndComeBack()
  await expect(hidden).toBeVisible()
  await page.reload()
  await expect(hidden).toBeVisible()
  await expect(page.getByText(SECRET)).toHaveCount(0)
})

test('an entry can be added while the journal stays hidden', async ({ page, request }) => {
  await write(request, 1, SECRET)
  await page.goto('/journal')
  await page.getByLabel('New journal entry').fill('Quiet day.\n\nWalked home.')
  await page.getByRole('button', { name: 'Save entry' }).click()
  await expect(page.getByText('Added to your journal')).toBeVisible()
  await expect(page.getByLabel('New journal entry')).toHaveValue('')
  await expect(page.getByText('Quiet day.')).toHaveCount(0)
  await expect.poll(async () => (await (await request.get('/api/journal')).json()).entries[0].text).toBe('Quiet day.\n\nWalked home.')
})

test('unsaved words are hidden and kept', async ({ page, request }) => {
  await write(request, 1, SECRET)
  await page.goto('/journal')
  await page.getByLabel('New journal entry').fill('Half a thought')
  await goOutOfView(page)
  await expect(page.getByLabel('New journal entry')).toHaveCount(0)
  await page.reload()
  await page.getByRole('button', { name: 'Carry on with your unfinished entry' }).click()
  await expect(page.getByLabel('New journal entry')).toHaveValue('Half a thought')

  // The same for changes to an entry already there.
  await page.getByRole('main').getByRole('button', { name: 'Show journal' }).first().click()
  await page.getByRole('button', { name: 'Edit entry' }).click()
  await page.getByLabel('Journal entry', { exact: true }).fill('Changed my mind')
  await page.getByRole('button', { name: 'Hide journal' }).click()
  await expect(page.getByLabel('Journal entry', { exact: true })).toHaveCount(0)
  await page.getByRole('main').getByRole('button', { name: 'Show journal' }).first().click()
  await expect(page.getByLabel('Journal entry', { exact: true })).toHaveValue('Changed my mind')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByText('Changed my mind')).toBeVisible()
  await expect.poll(async () => (await (await request.get('/api/journal')).json()).entries[0].text).toBe('Changed my mind')
})

test('a spoken entry can be checked first or saved straight away', async ({ page, request }) => {
  const { planning } = await pretendSpeech(page, ['Slept', 'well', 'for', 'once.'])
  await page.goto('/journal')
  await page.getByRole('button', { name: 'Speak your entry' }).click()
  await expect(page.getByText('Slept well')).toBeVisible()
  await page.getByRole('button', { name: 'Stop' }).click()
  await expect(page.getByLabel('New journal entry')).toHaveValue('Slept well for once.')

  await page.getByRole('button', { name: 'Speak your entry' }).click()
  await expect(page.getByText('Slept well for once. Slept')).toBeVisible()
  await page.getByRole('button', { name: 'Save entry' }).click()
  await expect
    .poll(async () => (await (await request.get('/api/journal')).json()).entries.map((e: { text: string }) => e.text))
    .toEqual(['Slept well for once. Slept well for once.'])
  // What's said is written down, never searched for tasks and notes.
  expect(planning).not.toContain(true)
})

test('words spoken so far survive leaving the page', async ({ page }) => {
  await pretendSpeech(page, ['Slept', 'well', 'for', 'once.'])
  await page.goto('/journal')
  await page.getByRole('button', { name: 'Speak your entry' }).click()
  await expect(page.getByText('Slept well for')).toBeVisible()
  await page.reload()
  await page.getByRole('button', { name: 'Carry on with your unfinished entry' }).click()
  await expect(page.getByLabel('New journal entry')).toHaveValue(/^Slept well for/)
})

test('a deleted entry can be put back', async ({ page, request }) => {
  await write(request, 1, SECRET)
  await page.goto('/journal')
  await page.getByRole('main').getByRole('button', { name: 'Show journal' }).first().click()
  await page.getByRole('button', { name: 'Edit entry' }).click()
  await page.getByRole('button', { name: 'Delete' }).click()
  await expect(page.getByText(SECRET)).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect.poll(async () => (await (await request.get('/api/journal')).json()).entries.length).toBe(1)
})
