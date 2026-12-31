import { expect, test, type Page } from '@playwright/test'
import { createNote } from './helpers'

test.use({ viewport: { width: 412, height: 915 }, hasTouch: true, isMobile: true })

const PIXEL = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64')
const task = (text: string) => ({ type: 'task', text, due: null, repeat: null, list: null, priority: 0 })

/** Pretends the server can read handwriting, and that it finds this on whatever page is added. */
async function pretendToRead(page: Page, kind: string, texts: string[]) {
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), scan_tasks: 'claude' } })
  })
  await page.route('**/things-to-do*', (route) => route.fulfill({ json: { kind, actions: texts.map(task) } }))
}

async function uploadPhoto(page: Page, name: string) {
  await page.goto('/home')
  await page.getByRole('button', { name: 'New', exact: true }).click()
  const choosing = page.waitForEvent('filechooser')
  await page.getByRole('region', { name: 'Scan' }).getByRole('button', { name: 'Photos' }).click()
  await (await choosing).setFiles({ name, mimeType: 'image/png', buffer: PIXEL })
}

test('the + adds what the page is about, and the arrow opens the rest', async ({ page }) => {
  await page.goto('/tasks')
  await page.getByRole('button', { name: 'New task', exact: true }).click()
  await expect(page.getByPlaceholder(/^New task/)).toBeFocused()

  await page.goto('/habits')
  await page.getByRole('button', { name: 'Add something else' }).click()
  const sheet = page.getByRole('dialog', { name: 'New' })
  await sheet.getByRole('button', { name: 'Journal' }).click()
  await expect(page.getByLabel('New journal entry')).toBeFocused()
  await expect(page).toHaveURL(/\/journal$/)
  // Out of the way while typing. The page left behind takes its own + with it.
  await expect(page.getByRole('button', { name: 'New entry', exact: true })).toBeHidden()
  await page.getByLabel('New journal entry').blur()
  await expect(page.getByRole('button', { name: 'New entry', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'New habit', exact: true })).toHaveCount(0)

  // Home isn't about one thing, so its + opens the sheet.
  await page.goto('/home')
  await expect(page.getByRole('button', { name: 'Add something else' })).toHaveCount(0)
  await page.getByRole('button', { name: 'New', exact: true }).click()
  await expect(sheet.getByRole('button', { name: 'Task' })).toBeInViewport()
})

test('a photo of a to-do list becomes tasks, and the page can still be kept', async ({ page, request }) => {
  await pretendToRead(page, 'list', ['Ring the plumber', 'Blurry line', 'Return books'])
  await uploadPhoto(page, 'jobs.png')
  const sheet = page.getByRole('dialog', { name: 'This looks like a to-do list' })
  await sheet.getByRole('checkbox', { name: /Blurry line/ }).uncheck()
  await sheet.getByRole('textbox').last().fill('Return library books')
  await sheet.getByRole('button', { name: 'Add 2 tasks' }).click()
  await expect(page).toHaveURL(/\/tasks$/)
  await expect(page.getByText('Return library books')).toBeVisible()
  await expect(page.getByText('Blurry line')).toHaveCount(0)
  const photos = async () => (await (await request.get('/api/items')).json()).items.filter((i: { title: string }) => /jobs/i.test(i.title)).length
  await expect.poll(photos).toBe(0)
  await page.getByRole('button', { name: 'Keep the page too' }).click()
  await expect.poll(photos).toBe(1)
})

test('a list can be kept as a note, and nothing is added', async ({ page, request }) => {
  await pretendToRead(page, 'list', ['Paint the shed'])
  await uploadPhoto(page, 'shed.png')
  await page.getByRole('button', { name: 'Keep it as a note instead' }).click()
  await expect(page.getByRole('dialog', { name: 'This looks like a to-do list' })).toHaveCount(0)
  await expect(page).toHaveURL(/item=/)
  const tasks = await (await request.get('/api/tasks')).json()
  expect(tasks.filter((t: { text: string }) => t.text === 'Paint the shed')).toHaveLength(0)
})

test('other notes with things to do only offer them', async ({ page }) => {
  await pretendToRead(page, 'some', ['Ask about tiles', 'Get a second quote'])
  await uploadPhoto(page, 'kitchen.png')
  await expect(page.getByText('2 things to do on this page')).toBeVisible()
  await expect(page.getByRole('dialog', { name: 'Things to do on this page' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Add', exact: true }).click()
  await page.getByRole('button', { name: 'Add 2 tasks' }).click()
  await expect(page.getByText('2 things to do on this page')).toHaveCount(0)
  // The note stays.
  await expect(page).toHaveURL(/item=/)
})

test.describe('on a tablet', () => {
  test.use({ viewport: { width: 1180, height: 820 } })

  test('the menu says Scan, as there is a camera', async ({ page }) => {
    await page.goto('/home')
    await page.getByRole('button', { name: /^(New|More ways to add)$/ }).click()
    const menu = page.getByRole('menu', { name: 'New' })
    await expect(menu.getByRole('menuitem', { name: 'Scan' })).toBeVisible()
    await expect(menu.getByRole('menuitem', { name: 'Upload' })).toHaveCount(0)
    await pretendToRead(page, 'list', [])
    await page.goto('/tasks')
    await expect(page.getByRole('button', { name: 'Scan a to-do list' })).toBeVisible()
  })
})

test.describe('on a computer', () => {
  test.use({ viewport: { width: 1280, height: 800 }, hasTouch: false, isMobile: false })

  test('the narrow sidebar’s + offers everything', async ({ page, request }) => {
    await createNote(request, 'Something here', 'Hello')
    await page.goto('/home')
    await page.getByRole('button', { name: 'New', exact: true }).click()
    const menu = page.getByRole('menu', { name: 'New' })
    await expect(menu.getByRole('menuitem')).toContainText([/Note/, /Task/, /Journal/, /^Upload$/, /New recipe/, /Record meeting/])
    await page.keyboard.press('Escape')
    await expect(menu).toHaveCount(0)
    // A narrow window gets the phone's sheet, but still has no camera.
    await page.setViewportSize({ width: 600, height: 800 })
    await page.getByRole('button', { name: 'New', exact: true }).click()
    const upload = page.getByRole('region', { name: 'Upload' })
    await expect(upload.getByRole('button')).toHaveText(['Photos', 'Files'])
    await page.keyboard.press('Escape')
    await page.setViewportSize({ width: 1280, height: 800 })
    // Pages keep their own button, as nothing floats over them here.
    await page.goto('/notebooks')
    await expect(page.getByRole('button', { name: 'New notebook' })).toHaveCount(1)
    // Nor is there a camera to scan a to-do list with.
    await pretendToRead(page, 'list', [])
    const read = page.waitForResponse('**/api/settings')
    await page.goto('/tasks')
    await read
    await expect(page.getByPlaceholder(/^New task/)).toBeVisible()
    await expect(page.getByRole('button', { name: /to-do list/ })).toHaveCount(0)
  })
})
