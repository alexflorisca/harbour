import { expect, test, type Page } from '@playwright/test'
import { createNote } from './helpers'

test.use({ viewport: { width: 412, height: 915 }, hasTouch: true, isMobile: true })

/** Opens the search with the magnifier in the corner of a page. */
async function searchFrom(page: Page, path: string) {
  await page.goto(path)
  await page.getByRole('button', { name: 'Search', exact: true }).tap()
  const box = page.locator('[cmdk-input]')
  await expect(box).toBeFocused()
  return box
}

const group = (page: Page, name: string) => page.locator('[cmdk-group]').filter({ has: page.getByText(name, { exact: true }) })

test('every page has the magnifier', async ({ page }) => {
  for (const path of [
    '/home',
    '/tasks',
    '/calendar',
    '/email',
    '/habits',
    '/plants',
    '/money',
    '/journal',
    '/contacts',
    '/notebooks',
    '/meals',
    '/ask',
    '/settings',
  ]) {
    await page.goto(path)
    await expect(page.getByRole('main').getByRole('button', { name: 'Search', exact: true }), path).toBeInViewport()
  }
  await page.goto('/?view=notes')
  await expect(page.getByRole('button', { name: 'Search', exact: true })).toBeInViewport()
})

test('a page’s own things come first, once, then everything else', async ({ page, request }) => {
  await request.post('/api/habits', { data: { name: 'Marimba practice' } })
  await request.post('/api/tasks', { data: { text: 'Tune the marimba' } })
  await createNote(request, 'Marimba lessons', 'Tuesdays at six.')
  await (await searchFrom(page, '/habits')).fill('marimba')
  await expect(group(page, 'Habits').getByRole('option')).toHaveText([/Marimba practice/])
  await expect(group(page, 'Everywhere else').getByRole('option')).toHaveText([/Tune the marimba/, /Marimba lessons/])

  // A pill narrows it to one kind, whichever page it was opened on.
  await page.getByRole('button', { name: 'Tasks', exact: true }).tap()
  await expect(page.locator('[cmdk-input]')).toHaveAttribute('placeholder', 'Search Tasks')
  await expect(page.getByRole('option')).toHaveText([/Tune the marimba/])

  await page.getByRole('button', { name: 'Everything', exact: true }).tap()
  await page.getByRole('option', { name: /Marimba practice/ }).tap()
  await expect(page.getByRole('button', { name: /^Marimba practice/, expanded: true })).toBeInViewport()
})

test('a task that isn’t there can be added from the search', async ({ page }) => {
  await (await searchFrom(page, '/tasks')).fill('Polish the sousaphone')
  await page.getByRole('option', { name: 'Add “Polish the sousaphone” as a task' }).tap()
  const box = page.getByPlaceholder(/New task/)
  await expect(box).toHaveValue('Polish the sousaphone')
  await expect(box).toBeFocused()
  // It was offered once, not every time the page is opened.
  await page.reload()
  await expect(box).toHaveValue('')
})

test('the journal is searched only from its own page, while it is shown', async ({ page, request }) => {
  const entry = { id: 'a'.repeat(32), day: '2026-12-01', text: 'Heard a glockenspiel by the pier.', written_at: '2026-12-01T21:00:00Z' }
  expect((await request.post('/api/journal', { data: entry })).status()).toBe(204)
  const found = page.getByRole('option', { name: /by the pier/ })
  const nothing = page.getByText('Nothing matches “glockenspiel”')

  // Hidden, as it is until someone shows it.
  await (await searchFrom(page, '/journal')).fill('glockenspiel')
  await expect(nothing).toBeVisible()
  await expect(page.getByRole('button', { name: 'Journal', exact: true })).toHaveCount(0)

  await page.evaluate(() => localStorage.setItem('harbour.journal.shown', '1'))
  await (await searchFrom(page, '/habits')).fill('glockenspiel')
  await expect(page.getByRole('button', { name: 'Journal', exact: true })).toHaveCount(0)
  await expect(page.getByText('Nothing here matches.')).toBeVisible()
  await expect(found).toHaveCount(0)

  await (await searchFrom(page, '/journal')).fill('glockenspiel')
  await found.tap()
  await expect(page.getByText(entry.text)).toBeInViewport()
  // What was looked for in the journal isn't offered as a recent search elsewhere.
  await searchFrom(page, '/home')
  await expect(page.getByText('glockenspiel')).toHaveCount(0)
})

test('a notebook’s search starts with that notebook', async ({ page, request }) => {
  const notebook = await (await request.post('/api/notebooks', { data: { name: 'Orchestra' } })).json()
  await request.post('/api/items', { data: { title: 'Bassoon reeds', body_html: '<p>Order more.</p>', notebook_id: notebook.id } })
  await createNote(request, 'Bassoon concert', 'At the town hall.')
  await (await searchFrom(page, `/?notebook=${notebook.id}`)).fill('bassoon')
  await expect(group(page, 'Orchestra').getByRole('option')).toHaveText([/Bassoon reeds/])
  await expect(group(page, 'Everywhere else').getByRole('option')).toHaveText([/Bassoon concert/])
})

test.describe('on desktop', () => {
  test.use({ viewport: { width: 1280, height: 800 }, hasTouch: false, isMobile: false })

  const chosen = (page: Page) => page.locator('[cmdk-item][data-selected="true"]')
  const preview = (page: Page) => page.getByRole('complementary', { name: 'Preview' })

  test('↓ goes through the results from the first, however late they come', async ({ page, request }) => {
    for (const n of [1, 2]) await createNote(request, `Meeting ropes ${n}`, 'By the slipway.')
    // “Transcribe a meeting” is there at once, and the results arrive above it.
    await page.route(/\/api\/(items|records|search)/, async (r) => {
      await new Promise((done) => setTimeout(done, 700))
      await r.continue()
    })
    await page.goto('/home')
    await page.getByRole('button', { name: /^Search/ }).first().click()
    await page.locator('[cmdk-input]').fill('meeting')
    await expect(chosen(page)).toHaveText(/Transcribe a meeting/)
    const found = page.getByRole('option', { name: /ropes/ })
    await expect(found).toHaveCount(2)
    await expect(chosen(page)).toHaveText(await found.nth(0).innerText().then((t) => t.replace(/\n/g, '')))
    await page.keyboard.press('ArrowDown')
    await expect(chosen(page)).toContainText(/ropes/)
    await expect(found.nth(1)).toHaveAttribute('data-selected', 'true')
    await page.keyboard.press('ArrowUp')
    await expect(found.nth(0)).toHaveAttribute('data-selected', 'true')
  })

  test('the preview follows the highlight, and shows how to reach a contact', async ({ page, request }) => {
    const person = { name: 'Ottoline Quill', org: 'Quill Sails', phones: ['020 7946 0100'], emails: ['ottoline@example.com'] }
    expect((await request.post('/api/contacts/own', { data: person })).status()).toBe(201)
    await request.post('/api/tasks', { data: { text: 'Ring Ottoline Quill' } })
    await createNote(request, 'Ottoline’s sail plan', 'Two reefs in the main.')
    await page.goto('/home')
    await page.getByRole('button', { name: /^Search/ }).first().click()
    await page.locator('[cmdk-input]').fill('ottoline')
    await expect(page.getByRole('option', { name: /sail plan/ })).toBeVisible()
    await expect(page.getByRole('option', { name: /Ottoline Quill.*Contact/ })).toBeVisible()
    const reach = async () => {
      await expect(preview(page).getByRole('heading', { name: 'Ottoline Quill' })).toBeVisible()
      for (const text of ['Quill Sails', '020 7946 0100', 'ottoline@example.com', 'Ring Ottoline Quill'])
        await expect(preview(page)).toContainText(text)
    }
    await expect(preview(page).getByRole('heading')).toHaveText('Ring Ottoline Quill')
    await page.keyboard.press('ArrowDown')
    await expect(chosen(page)).toHaveText(/Contact/)
    await reach()
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/contact-preview.png` })
    await page.keyboard.press('ArrowDown')
    await expect(preview(page)).toContainText('Two reefs in the main.')

    // Narrowed to contacts, it is the same, and Enter opens them.
    await page.getByRole('button', { name: 'Contacts', exact: true }).last().click()
    await expect(chosen(page)).toHaveText(/Ottoline Quill/)
    await reach()
    await page.keyboard.press('Enter')
    await expect(page.getByRole('dialog', { name: 'Ottoline Quill' })).toBeVisible()
  })
})
