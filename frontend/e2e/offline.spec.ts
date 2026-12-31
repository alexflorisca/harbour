import { expect, test, type Page } from '@playwright/test'
import { startNote } from './helpers'

/** Whether the app is on the device, and with it something whose key includes `part`. */
const kept = (page: Page, store: 'pages' | 'notes', part: string) =>
  page.evaluate(
    async ([store, part]) => {
      if (!navigator.serviceWorker.controller) return false
      const db = await new Promise<IDBDatabase>((r) => {
        const q = indexedDB.open('harbour', 1)
        q.onsuccess = () => r(q.result)
      })
      const keys = await new Promise<IDBValidKey[]>((r) => {
        const q = db.transaction(store).objectStore(store).getAllKeys()
        q.onsuccess = () => r(q.result)
      })
      db.close()
      return keys.some((k) => String(k).includes(part))
    },
    [store, part],
  )

/** Waits until the app and everything it reads offline are on the device. */
const keptOnDevice = (page: Page, noteId: string) => expect.poll(() => kept(page, 'notes', noteId), { timeout: 20_000 }).toBe(true)

const note = async (page: Page, title: string, body: string) =>
  (await (await page.request.post('/api/items', { data: { title, body_html: `<p>${body}</p>` } })).json()).id as string
const notes = async (page: Page, q: string) =>
  (await (await page.request.get(`/api/items?q=${q}`)).json()).items.map((i: { title: string }) => i.title)
const text = async (page: Page, id: string) => (await (await page.request.get(`/api/items/${id}`)).json()).body_text as string

async function addTask(page: Page, text: string) {
  await page.getByPlaceholder(/^New task/).fill(text)
  await page.keyboard.press('Enter')
}

test('write notes and tasks with no connection, and they are sent later', async ({ page, context }) => {
  const id = await note(page, 'Greenhouse', 'Order glass')
  await page.goto('/')
  await keptOnDevice(page, id)
  await context.setOffline(true)

  // Opened cold, never having been opened before.
  await page.goto(`/?item=${id}`)
  const body = page.locator('.ProseMirror')
  await expect(body).toContainText('Order glass')
  await body.click()
  await page.keyboard.press('End')
  await page.keyboard.type(' and putty')
  await page.waitForTimeout(1500)

  await startNote(page)
  await expect(page.getByPlaceholder('Untitled')).toHaveValue('')
  await page.getByPlaceholder('Untitled').fill('Trainside thoughts')
  await page.locator('.ProseMirror').click()
  await page.keyboard.type('Tunnel ahead')
  await page.waitForTimeout(1500)

  await page.goto('/tasks')
  await addTask(page, 'Water tomatoes')
  await expect(page.getByText('Water tomatoes')).toBeVisible()

  // Closing the app loses nothing.
  await page.goto('/')
  await page.getByRole('complementary').getByRole('button', { name: 'All items' }).click()
  await expect(page.getByText('3 changes to send')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('Trainside thoughts').first()).toBeVisible()
  await page.goto('/tasks')
  await expect(page.getByText('Water tomatoes')).toBeVisible()

  await context.setOffline(false)
  await expect.poll(() => text(page, id), { timeout: 15_000 }).toBe('Order glass and putty')
  await expect.poll(() => notes(page, 'Tunnel')).toEqual(['Trainside thoughts'])
  await expect
    .poll(
      async () => (await (await page.request.get('/api/tasks')).json()).filter((t: { text: string }) => t.text === 'Water tomatoes').length,
    )
    .toBe(1)
  await expect(page.getByText(/to send/)).toBeHidden()
  await expect(page.getByText('Water tomatoes')).toHaveCount(1)
})

test('a note changed in both places keeps both versions', async ({ page, context }) => {
  const id = await note(page, 'Shed', 'Measure door')
  await page.goto('/')
  await keptOnDevice(page, id)
  await context.setOffline(true)
  await page.goto(`/?item=${id}`)
  await page.locator('.ProseMirror').click()
  await page.keyboard.press('End')
  await page.keyboard.type(' twice')
  await expect(page.getByText('1 change to send')).toBeVisible({ timeout: 15_000 })
  await page.waitForTimeout(500)
  await page.request.patch(`/api/items/${id}`, { data: { body_html: '<p>Door is 80 cm</p>' } })
  await context.setOffline(false)
  await expect(page.getByText('A note you edited offline was also changed elsewhere')).toBeVisible({ timeout: 15_000 })
  expect(await text(page, id)).toBe('Door is 80 cm')
  await expect(page.locator('.ProseMirror')).toContainText('Door is 80 cm')
  expect(await notes(page, 'twice')).toEqual(['Shed (conflict copy)'])
})

test('a change whose answer was lost is made once', async ({ page }) => {
  await page.goto('/tasks')
  let sent = 0
  await page.route('**/api/tasks', async (route) => {
    if (route.request().method() !== 'POST' || sent++) return route.fallback()
    await route.fetch()
    await route.abort()
  })
  await addTask(page, 'Post the parcel')
  await expect(page.getByText('Post the parcel')).toBeVisible()
  await expect.poll(() => sent, { timeout: 25_000 }).toBe(2)
  await page.waitForLoadState('networkidle')
  const tasks = await (await page.request.get('/api/tasks')).json()
  expect(tasks.filter((t: { text: string }) => t.text === 'Post the parcel')).toHaveLength(1)
})

test('contacts and their numbers open while the server is off', async ({ page }) => {
  const add = (name: string, phones: string[], emails: string[]) =>
    page.request.post('/api/contacts/own', { data: { name, phones, emails } })
  await add('Sam Example', ['07700 900123'], ['sam@example.com'])
  await add('Priya Example', ['07700 900456'], [])
  // The Contacts page is never opened while there is a connection.
  await page.goto('/')
  await expect.poll(() => kept(page, 'pages', '["contacts","everyone",""]'), { timeout: 20_000 }).toBe(true)
  await page.route('**/api/**', (route) => route.abort())

  await page.goto('/contacts')
  await expect(page.getByText('Can’t reach Harbour')).toBeVisible({ timeout: 15_000 })
  await page.getByRole('link', { name: 'Sam Example' }).click()
  const sam = page.getByRole('dialog', { name: 'Sam Example' })
  await expect(sam.getByRole('link', { name: '07700 900123' })).toHaveAttribute('href', /^tel:/)

  // By the address on an event's guest, opened cold.
  await page.goto('/?contact=mail%3Asam%40example.com')
  await expect(sam.getByRole('link', { name: '07700 900123' })).toBeVisible()
  await sam.getByRole('button', { name: 'Close' }).click()

  // Found by searching from any page, here by part of a number.
  await page.keyboard.press('ControlOrMeta+k')
  await page.getByRole('combobox', { name: 'Search' }).fill('900456')
  await page.getByRole('option', { name: /Priya Example/ }).click()
  await expect(page.getByRole('dialog', { name: 'Priya Example' }).getByRole('link', { name: '07700 900456' })).toBeVisible()

  // A number changed meanwhile replaces the one kept.
  const [person] = await (await page.request.get('/api/contacts?q=priya')).json()
  await page.request.put(`/api/contacts/own/${person.id}`, { data: { name: person.name, phones: ['07700 900789'], emails: [] } })
  await page.unroute('**/api/**')
  await page.goto(`/contacts?contact=${encodeURIComponent(person.id)}`)
  await expect(page.getByRole('dialog', { name: 'Priya Example' }).getByRole('link', { name: '07700 900789' })).toBeVisible()
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, serviceWorkers: 'block' })

  test('the offline notice stands beside the add button, level with it', async ({ page }) => {
    await page.goto('/tasks')
    const add = page.locator('[data-add-button=wide]')
    await expect(add).toBeVisible()
    await page.route('**/api/**', (route) => route.abort())
    await addTask(page, 'Post the parcel')
    const notice = page.getByRole('status').filter({ hasText: '1 change to send' })
    await page.getByPlaceholder(/^New task/).blur()
    await expect(notice).toBeVisible({ timeout: 15_000 })
    await expect(add).toBeVisible()
    // Once the button has folded to a plain +.
    await expect.poll(async () => (await add.boundingBox())!.width).toBeLessThan(50)
    const [left, right] = [(await notice.boundingBox())!, (await add.boundingBox())!]
    expect(left.x + left.width).toBeLessThan(right.x)
    expect(left.y + left.height).toBeCloseTo(right.y + right.height, 0)
    expect(left.height).toBeCloseTo(right.height, 0)
  })
})
