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
    // Until ↓, the keys are still in the box.
    const typing = page.locator('[data-typing]')
    await expect(typing).toHaveCount(1)
    await page.keyboard.press('ArrowDown')
    await expect(typing).toHaveCount(0)
    await expect(found.nth(0)).toHaveAttribute('data-selected', 'true')
    await page.keyboard.press('ArrowDown')
    await expect(found.nth(1)).toHaveAttribute('data-selected', 'true')
    await page.keyboard.press('ArrowUp')
    await expect(found.nth(0)).toHaveAttribute('data-selected', 'true')
    await page.keyboard.press('ArrowUp')
    await expect(typing).toHaveCount(1)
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

  test('← and → change what’s searched, except where they move through the words', async ({ page, request }) => {
    await createNote(request, 'Pontoon paint', 'Two coats.')
    await page.goto('/home')
    await page
      .getByRole('button', { name: /^Search/ })
      .first()
      .click()
    const box = page.locator('[cmdk-input]')
    await box.fill('pontoon')
    const pills = page.getByRole('group', { name: 'What to search' }).getByRole('button')
    const names = await pills.allInnerTexts()
    const on = (n: number) => expect(pills.nth(n)).toHaveAttribute('aria-pressed', 'true')
    const cursor = () => box.evaluate((el: HTMLInputElement) => el.selectionStart)
    expect(names.length).toBeGreaterThan(3)
    await page.keyboard.press('ArrowLeft')
    expect(await cursor()).toBe(6)
    await on(0)
    await page.keyboard.press('ArrowRight')
    await on(0)
    // From the end of the words → goes on to the next kind, and ← straight back.
    await page.keyboard.press('ArrowRight')
    await on(1)
    await page.keyboard.press('ArrowRight')
    await on(2)
    await page.keyboard.press('ArrowLeft')
    await page.keyboard.press('ArrowLeft')
    await on(0)
    expect(await cursor()).toBe(7)
    await expect(page.getByRole('option', { name: /Pontoon paint/ })).toBeVisible()
    await page.keyboard.press('ArrowDown')
    for (let n = 1; n < names.length; n++) await page.keyboard.press('ArrowRight')
    await on(names.length - 1)
    await expect(pills.last()).toBeInViewport({ ratio: 0.9 })
  })

  test('← in a contact opened from the search goes back to it as it was, and their details can be copied', async ({
    page,
    request,
    context,
  }) => {
    await context.grantPermissions(['clipboard-read', 'clipboard-write'])
    const copied = () => page.evaluate(() => navigator.clipboard.readText())
    for (const n of [...Array(30).keys()])
      await request.post('/api/contacts/own', {
        data: { name: `Wren Tide ${n + 10}`, phones: [`020 7946 01${n + 10}`], emails: [`wren${n + 10}@example.com`] },
      })
    await page.goto('/tasks')
    await page
      .getByRole('button', { name: /^Search/ })
      .first()
      .click()
    const box = page.locator('[cmdk-input]')
    await box.fill('wren tide')
    await page.getByRole('group', { name: 'What to search' }).getByRole('button', { name: 'Contacts' }).click()
    await expect(page.getByRole('option')).toHaveCount(30)
    for (let n = 0; n < 25; n++) await page.keyboard.press('ArrowDown')
    const name = (await preview(page).getByRole('heading').first().innerText()).trim()
    const n = name.slice(-2)
    const down = () => page.locator('[cmdk-list]').evaluate((el) => Math.round(el.scrollTop))
    const before = await down()
    expect(before).toBeGreaterThan(0)
    await preview(page)
      .getByRole('button', { name: `Copy 020 7946 01${n}` })
      .click()
    expect(await copied()).toBe(`020 7946 01${n}`)
    await expect(box).toBeFocused()

    await page.keyboard.press('Enter')
    const sheet = page.getByRole('dialog', { name })
    await expect(sheet).toBeVisible()
    await expect(box).toHaveCount(0)
    await sheet.getByRole('button', { name: `Copy wren${n}@example.com` }).click()
    expect(await copied()).toBe(`wren${n}@example.com`)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/contact-copy.png` })

    await page.keyboard.press('ArrowLeft')
    await expect(sheet).toHaveCount(0)
    await expect(box).toHaveValue('wren tide')
    await expect(box).toBeFocused()
    await expect(page).toHaveURL(/\/tasks$/)
    await expect(page.getByRole('button', { name: 'Contacts', exact: true, pressed: true })).toBeVisible()
    await expect(chosen(page)).toContainText(name)
    await expect.poll(down).toBe(before)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/back-to-search.png` })
    await page.keyboard.press('Escape')

    // Opened from somewhere else, there's no search to go back to.
    await page.goto('/contacts')
    await page.getByRole('link', { name, exact: true }).click()
    await expect(sheet).toBeVisible()
    await page.keyboard.press('ArrowLeft')
    await expect(sheet).toBeVisible()
    await expect(box).toHaveCount(0)
  })
})
