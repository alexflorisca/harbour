import { expect, test, type Page } from '@playwright/test'
import { createNote, editor, startNote } from './helpers'

// ⌘K before the app has mounted goes nowhere, so it is pressed again until the palette is open.
async function openPalette(page: Page) {
  const input = page.locator('[cmdk-input]')
  await expect(async () => {
    if (!(await input.isVisible())) await page.keyboard.press('ControlOrMeta+k')
    await expect(input).toBeVisible({ timeout: 1000 })
  }).toPass()
  return input
}

test('write a note, then find it from the palette despite a typo', async ({ page }) => {
  await page.goto('/')
  await startNote(page)
  await page.getByPlaceholder('Untitled').fill('Boiler service')
  const body = await editor(page)
  await body.pressSequentially('Annual boiler service booked with Vaillant engineer.')
  // Saving is debounced; wait for it to reach the server.
  await expect.poll(async () => (await (await page.request.get('/api/items?q=Vaillant')).json()).items.length).toBe(1)

  await page.goto('/')
  await (await openPalette(page)).fill('vailant')
  await expect(page.getByRole('option', { name: /Boiler service/ })).toBeVisible()
})

test('link notes with [[ and see the backlink', async ({ page, request }) => {
  const target = await createNote(request, 'Gas safety certificate', 'Expires in June.')
  const source = await createNote(request, 'Landlord checklist', 'Things to send:')
  await page.goto(`/?item=${source}`)
  const body = await editor(page)
  await page.keyboard.press('End')
  await body.pressSequentially(' [[')
  await body.pressSequentially('gas safety')
  await page.getByRole('option', { name: 'Gas safety certificate' }).click()
  const link = page.locator('.ProseMirror a', { hasText: 'Gas safety certificate' })
  await expect(link).toBeVisible()
  await expect.poll(async () => (await (await request.get(`/api/items/${target}`)).json()).backlinks.length).toBe(1)

  await link.click()
  // It opens over the note that links to it.
  const over = page.getByRole('dialog', { name: 'Note' })
  await expect(over.getByRole('textbox', { name: 'Title' })).toHaveValue('Gas safety certificate')
  await expect(over.getByRole('heading', { name: 'Linked from' })).toBeVisible()
  await expect(over.getByRole('button', { name: 'Landlord checklist', exact: true })).toBeVisible()
})

test('select several items and tag them at once', async ({ page, request }) => {
  await createNote(request, 'Bulk alpha', 'first')
  await createNote(request, 'Bulk beta', 'second')
  await page.goto('/?q=bulk')
  await page.getByRole('button', { name: 'Select items' }).click()
  await page.getByText('Bulk alpha', { exact: true }).first().click()
  await page.getByText('Bulk beta', { exact: true }).first().click()
  await expect(page.getByText('2 selected')).toBeVisible()
  await page.getByRole('button', { name: 'Add tag' }).click()
  await page.getByPlaceholder('Tag name, then Enter').fill('smoketest')
  await page.keyboard.press('Enter')
  await expect(page.getByText('Tagged 2 items')).toBeVisible()
  const tagged = await (await request.get('/api/items?tag=smoketest')).json()
  expect(tagged.items).toHaveLength(2)
})

test('the bookmarklet hands the page to the clip window', async ({ page, context }) => {
  const article = `<html><head><title>Repotting a monstera</title></head><body><article><h1>Repotting a monstera</h1>
    <p>Repot in spring into a pot one size larger, with chunky aroid mix: bark, perlite and coir.</p>
    <p>Water lightly for the first week while the roots settle.</p></article></body></html>`
  await page.route('https://plants.example/monstera', (route) => route.fulfill({ contentType: 'text/html', body: article }))
  await page.goto('https://plants.example/monstera')

  const settings = await context.newPage()
  await settings.goto('/settings?tab=import')
  const href = await settings.getByRole('link', { name: 'Save to Harbour' }).getAttribute('href')
  expect(href?.startsWith('javascript:')).toBeTruthy()
  await settings.close()

  const popup = context.waitForEvent('page')
  await page.evaluate((code) => new Function(decodeURIComponent(code.slice('javascript:'.length)))(), href!)
  const clip = await popup
  await expect(clip.getByPlaceholder('Title')).toHaveValue('Repotting a monstera')
  await clip.getByRole('button', { name: 'Save page' }).click()
  await expect(clip.getByText(/Saved|Already in Harbour/)).toBeVisible()

  const found = await (await page.request.get('http://localhost:8030/api/items?q=aroid perlite')).json()
  expect(found.items[0].title).toBe('Repotting a monstera')
})

test('home and duplicates pages load', async ({ page }) => {
  // The old Upcoming page is part of Home now.
  await page.goto('/upcoming')
  await expect(page.getByRole('heading', { name: /^Good (morning|afternoon|evening|night)/ })).toBeVisible()
  await page.goto('/duplicates')
  await expect(page.getByRole('heading', { name: 'Tidy up' })).toBeVisible()
})

test('home shows today’s things and leads to the rest of the app', async ({ page, request }) => {
  const today = new Date().toLocaleDateString('en-CA')
  await request.post('/api/tasks', { data: { text: 'Post the parcel', due: today } })
  // Late in the day it would be in “1 task can wait.”
  await page.clock.setSystemTime(new Date(`${today}T10:00:00`))
  await page.goto('/home')
  const important = page.getByRole('region', { name: 'Most important today' })
  await expect(important.getByText('Post the parcel')).toBeVisible()
  await important.getByRole('button', { name: 'Mark “Post the parcel” done' }).click()
  await expect(important.getByText('Post the parcel')).toHaveCount(0)

  await page.getByRole('navigation', { name: 'Places' }).getByRole('link', { name: 'Calendar' }).click()
  await expect(page).toHaveURL(/\/calendar$/)
})

test('a place opens out of its tile on Home at once, and back closes it', async ({ page }) => {
  const stage = page.locator('[data-stage]')
  const places = page.getByRole('navigation', { name: 'Places' })
  await page.goto('/home')
  await expect(stage).toHaveAttribute('data-stage', 'home')
  // The move is under way before anything of the next page is drawn.
  const answered = await places.getByRole('link', { name: 'Tasks' }).evaluate((tile: HTMLElement) => {
    tile.click()
    return document.querySelector<HTMLElement>('[data-stage]')!.dataset.stage
  })
  expect(answered).toBe('moving')
  await expect(page.getByRole('heading', { name: 'Tasks', exact: true })).toBeVisible()
  await expect(stage).toHaveAttribute('data-stage', 'page')
  await expect(places).toBeHidden()

  await page.goBack()
  await expect(places).toBeVisible()
  await expect(stage).toHaveAttribute('data-stage', 'home')
  await expect(page.getByRole('heading', { name: 'Tasks', exact: true })).toHaveCount(0)

  // Moves that interrupt each other end on the last page asked for.
  await page.evaluate(() => {
    history.forward()
    setTimeout(() => history.back(), 60)
    setTimeout(() => history.forward(), 150)
  })
  await page.waitForTimeout(200)
  await expect(stage).toHaveAttribute('data-stage', 'page')
  await expect(page).toHaveURL(/\/tasks$/)
  await expect(page.getByRole('heading', { name: 'Tasks', exact: true })).toBeVisible()
})

test('quick capture saves a note', async ({ page, request }) => {
  await page.goto('/capture')
  await page.getByPlaceholder('Jot something down, or paste a link…').fill('Spare fuses are in the drawer under the stairs.')
  await page.keyboard.press('ControlOrMeta+Enter')
  await expect(page.getByText('Saved')).toBeVisible()
  const found = await (await request.get('/api/items?q=spare fuses stairs')).json()
  expect(found.items).toHaveLength(1)
})

test('the search box says what it searches', async ({ page, request }) => {
  const name = `Recipes ${Date.now()}`
  const notebook = await (await request.post('/api/notebooks', { data: { name } })).json()
  const box = page.locator('input[data-list-search]')
  await page.goto('/?view=all')
  await expect(box).toHaveAttribute('placeholder', 'Search everything')
  await page.goto(`/?notebook=${notebook.id}`)
  await expect(box).toHaveAttribute('placeholder', `Search ${name}`)
  await page.goto('/?tag=dinner')
  await expect(box).toHaveAttribute('placeholder', 'Search #dinner')
  await page.goto('/?view=trash')
  await expect(box).toHaveAttribute('placeholder', 'Search trash')
})

test('arrow keys move through search results', async ({ page, request }) => {
  // A word of its own, so a repeated run doesn't find the notes an earlier one made.
  const word = `arrowtest${Date.now()}`
  const first = await createNote(request, `${word} one`, 'zebra crossing')
  const second = await createNote(request, `${word} two`, 'zebra crossing again')
  await page.goto(`/?q=${word}`)
  const box = page.getByPlaceholder('Search everything', { exact: true })
  // The keys move through results, so they have to be there.
  await expect(page.getByText(`${word} one`).first()).toBeVisible()
  await box.focus()
  await page.keyboard.press('ArrowDown')
  await expect(page).toHaveURL(new RegExp(`item=(${first}|${second})`))
  const opened = new URL(page.url()).searchParams.get('item')
  await page.keyboard.press('ArrowDown')
  await expect(page).toHaveURL(new RegExp(`item=${opened === first ? second : first}`))
})

test('the palette finds what lives outside notes, and a task only once', async ({ page, request }) => {
  await request.post('/api/habits', { data: { name: 'Xylophone practice' } })
  await request.post('/api/tasks', { data: { text: 'Tune the xylophone' } })
  await page.goto('/')
  await (await openPalette(page)).fill('xylophone')
  await expect(page.getByRole('option', { name: /Xylophone practice.*Habit/ })).toBeVisible()
  await expect(page.getByRole('option', { name: /Tune the xylophone/ })).toHaveCount(1)
  await page.getByRole('option', { name: /Xylophone practice/ }).click()
  await expect(page).toHaveURL(/habits/)
})

test('the palette completes a tag filter', async ({ page, request }) => {
  await request.post('/api/items', { data: { title: 'Completion target', body_html: '<p>quokka</p>', tags: ['wildlife'] } })
  await page.goto('/')
  await (await openPalette(page)).fill('quokka #wild')
  await page.getByRole('option', { name: /wildlife/ }).click()
  await expect(page.locator('[cmdk-input]')).toHaveValue('quokka #wildlife ')
  await expect(page.getByRole('option', { name: /Completion target/ })).toBeVisible()
})

test('tidy up page loads', async ({ page }) => {
  await page.goto('/tidy')
  await expect(page.getByRole('heading', { name: 'Tidy up' })).toBeVisible()
})

test('a note trashed from Tidy up leaves it at once', async ({ page, request }) => {
  const made = await request.post('/api/items', { data: { title: 'Boat varnish', body_html: '<p>Two coats, sanded between.</p>' } })
  const { id } = await made.json()
  const item = (await (await request.get('/api/items')).json()).items.find((i: { id: string }) => i.id === id)
  // The server is slow to work the suggestions out again, so what it says next never arrives.
  let asked = 0
  await page.route('**/api/suggestions', (route) => {
    if (!asked++) return route.fulfill({ json: [{ item, notebook: { id: 'b', name: 'Boat', sure: true } }] })
  })
  await page.goto('/tidy')
  const row = page.getByRole('listitem').filter({ hasText: 'Boat varnish' })
  await row.getByRole('button', { name: 'Boat varnish' }).click()
  await page.getByRole('button', { name: 'More', exact: true }).last().click()
  await page.getByRole('menuitem', { name: 'Move to trash' }).click()
  await expect(page.getByText('Moved to trash')).toBeVisible()
  await expect(row).toHaveCount(0)
  await expect(page.getByText('Nothing to tidy')).toBeVisible()
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})

test('open Tasks side by side while writing a note', async ({ page, request }) => {
  await request.post('/api/tasks', { data: { text: 'Renew passport' } })
  await page.goto('/')
  await startNote(page)
  await page.getByPlaceholder('Untitled').fill('Trip plan')
  const main = page.url()

  // Right-click Tasks in the sidebar shows the menu; the new note fills the screen, so open the sidebar via ⌘K.
  await (await openPalette(page)).fill('Open Tasks side by side')
  await page.getByRole('option', { name: 'Open Tasks side by side' }).click()
  const side = page.getByRole('region', { name: 'Side by side' })
  await expect(side.getByText('Renew passport')).toBeVisible()
  // The main page stays where it was, and the note can still be written.
  expect(page.url()).toBe(main)
  await expect(page.getByPlaceholder('Untitled')).toHaveValue('Trip plan')

  // It's kept across a reload, and closes from its own bar.
  await page.reload()
  await expect(side.getByText('Renew passport')).toBeVisible()
  await side.getByRole('button', { name: 'Close the side page' }).click()
  await expect(side).toHaveCount(0)

  // Shift-click a place in the sidebar opens it beside.
  await page.goto('/home')
  await page.getByRole('complementary').getByRole('button', { name: /^Tasks/ }).click({ modifiers: ['Shift'] })
  await expect(side.getByText('Renew passport')).toBeVisible()
  await expect(page).toHaveURL(/\/home$/)
})

test('⌘-click a note in the list opens it beside the open one', async ({ page, request }) => {
  const first = await createNote(request, 'Packing list', 'Socks.')
  await createNote(request, 'Itinerary', 'Day one: Lisbon.')
  await page.goto(`/?item=${first}`)
  await page.getByRole('button', { name: /Itinerary/ }).first().click({ modifiers: ['ControlOrMeta'] })
  const side = page.getByRole('region', { name: 'Side by side' })
  await expect(side.getByText('Day one: Lisbon.')).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`item=${first}`))
  await side.getByRole('button', { name: 'Close the side page' }).click()
})

test('a YouTube address pasted on an empty line plays in the note', async ({ page, request }) => {
  const id = await createNote(request, 'Things to watch', 'Talks:')
  await page.goto(`/?item=${id}`)
  const body = await editor(page)
  await body.press('ControlOrMeta+End')
  await body.press('Enter')
  const paste = (text: string) =>
    body.evaluate((el, text) => {
      const data = new DataTransfer()
      data.setData('text/plain', text)
      el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }))
    }, text)
  await paste('https://youtu.be/dQw4w9WgXcQ?t=90')
  const frame = body.locator('div[data-youtube-video] iframe')
  await expect(frame).toHaveAttribute('src', /youtube-nocookie\.com\/embed\/dQw4w9WgXcQ\?start=90/)
  // Writing carries on below the video.
  await body.pressSequentially('After the video')
  // Pasted into a line of text, the address stays a link.
  await body.pressSequentially(' and ')
  await paste('https://youtu.be/dQw4w9WgXcQ')
  await expect(frame).toHaveCount(1)
  await expect.poll(async () => (await (await request.get(`/api/items/${id}`)).json()).body_html).toContain('data-youtube-video')
  await page.reload()
  await expect(page.locator('.ProseMirror div[data-youtube-video] iframe')).toHaveCount(1)
  await expect(page.locator('.ProseMirror p', { hasText: 'After the video' })).toBeVisible()
})

test('a new note left empty is deleted, and one with text is kept', async ({ page }) => {
  const newNote = async () => {
    await startNote(page)
    await expect(page).toHaveURL(/item=[0-9a-f]{32}/)
    await expect(page.locator('.ProseMirror')).toBeVisible()
    return new URL(page.url()).searchParams.get('item')
  }
  await page.goto('/')
  const empty = await newNote()
  await page.goBack()
  await expect.poll(async () => (await page.request.get(`/api/items/${empty}`)).status()).toBe(404)

  const written = await newNote()
  const body = await editor(page)
  await body.pressSequentially('Call the vet')
  await page.goBack()
  await expect.poll(async () => (await (await page.request.get(`/api/items/${written}`)).json()).body_text).toContain('Call the vet')
})

test('⌘-click a web link in a note opens it in a new tab', async ({ page, request }) => {
  const r = await request.post('/api/items', {
    data: { title: 'Bookmarks', body_html: '<p>See <a href="https://example.com/docs">the docs</a>.</p>' },
  })
  const id = (await r.json()).id
  await page.goto(`/?item=${id}`)
  // Stop the new tab actually loading the outside page.
  await page.context().route('https://example.com/**', (route) => route.fulfill({ body: 'ok' }))
  const opened = page.context().waitForEvent('page')
  await page.locator('.ProseMirror a', { hasText: 'the docs' }).click({ modifiers: ['ControlOrMeta'] })
  expect((await opened).url()).toBe('https://example.com/docs')
  await expect(page).toHaveURL(new RegExp(`item=${id}`))
})

test('notebooks in the sidebar don’t offer side by side, pages do', async ({ page, request }) => {
  await request.post('/api/notebooks', { data: { name: 'Flat' } })
  await page.goto('/home')
  const sidebar = page.getByRole('complementary')
  await sidebar.getByRole('button', { name: 'Home' }).first().waitFor()
  const expand = page.getByRole('button', { name: 'Show the sidebar' })
  if (await expand.isVisible()) await expand.click()
  await expect(sidebar.getByRole('button', { name: 'Flat', exact: true })).not.toHaveAttribute('data-nav')
  await expect(sidebar.getByRole('button', { name: 'All items', exact: true })).not.toHaveAttribute('data-nav')
  await expect(sidebar.getByRole('button', { name: /^Tasks/ }).first()).toHaveAttribute('data-nav', '')
})

test('a habit is deleted only once that is confirmed', async ({ page, request }) => {
  const habit = await (await request.post('/api/habits', { data: { name: 'Juggle' } })).json()
  await request.put(`/api/habits/${habit.id}/days/2026-01-05`)
  await page.goto('/habits')
  await page.getByRole('button', { name: /^Juggle .*this week/ }).click()
  const row = page.getByRole('listitem').filter({ hasText: 'Juggle' })
  await row.getByRole('button', { name: 'Delete', exact: true }).click()
  const sheet = page.getByRole('alertdialog')
  await sheet.getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByRole('button', { name: 'Juggle: done today' })).toBeVisible()

  await row.getByRole('button', { name: 'Delete', exact: true }).click()
  await sheet.getByRole('button', { name: 'Delete' }).click()
  await expect(page.getByRole('button', { name: 'Juggle: done today' })).toHaveCount(0)
  expect(await (await request.get('/api/habits?since=2026-01-01')).json()).not.toContainEqual(expect.objectContaining({ name: 'Juggle' }))
})

test('a habit done twice a day has a tick for each time', async ({ page, request }) => {
  await page.goto('/habits')
  await page.getByRole('button', { name: 'New habit' }).first().click()
  await page.getByRole('textbox', { name: 'Habit' }).fill('Floss')
  await page.getByRole('button', { name: 'Morning', exact: true }).click()
  await page.getByRole('button', { name: 'Evening', exact: true }).click()
  await page.getByRole('button', { name: 'Add habit' }).click()

  const morning = page.getByRole('button', { name: 'Floss, morning: done today' })
  const evening = page.getByRole('button', { name: 'Floss, evening: done today' })
  await morning.click()
  await expect(morning).toHaveAttribute('aria-pressed', 'true')
  await expect(evening).toHaveAttribute('aria-pressed', 'false')
  await evening.click()
  await expect(evening).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('button', { name: 'Floss 1 of 7 this week' })).toHaveCount(2)
  const floss = async () => (await (await request.get('/api/habits?since=2026-01-01')).json()).find((h: { name: string }) => h.name === 'Floss')
  await expect.poll(async () => (await floss()).total).toBe(1)
})
