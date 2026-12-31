import { expect, test } from '@playwright/test'
import { createNote } from './helpers'

// A touch screen, where small buttons get a larger area to tap (the `tap` utility).
test.use({ viewport: { width: 412, height: 915 }, hasTouch: true, isMobile: true })

test('the menu button opens the menu after switching a list to icons', async ({ page, request }) => {
  await createNote(request, 'Lemon tart', 'Bake for 30 minutes.')
  await page.goto('/?view=all')
  // Tapped by position, as a finger does, so anything lying over the button gets the tap instead.
  const tap = async (name: string) => {
    const box = (await page.getByRole('button', { name, exact: true }).boundingBox())!
    await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2)
  }
  await tap('Show as icons')
  await expect(page.getByRole('button', { name: 'Show as a list' })).toBeVisible()
  await tap('Open menu')
  await expect(page.getByRole('complementary')).toBeInViewport()
  await expect(page.getByRole('button', { name: 'Show as a list' })).toBeVisible()
})

test('the menu and search stay in reach however far down Home is scrolled', async ({ page, request }) => {
  const today = new Date().toLocaleDateString('en-CA')
  for (let n = 1; n <= 8; n++) await request.post('/api/tasks', { data: { text: `Parcel ${n}`, due: today } })
  const status = 24
  const phone = await page.context().newCDPSession(page)
  await phone.send('Emulation.setSafeAreaInsetsOverride', { insets: { top: status } })
  await page.setViewportSize({ width: 412, height: 600 })
  // Late in the day the tasks would be folded into one line.
  await page.clock.setSystemTime(new Date(new Date().setHours(10, 0, 0, 0)))
  await page.goto('/home')
  await page.getByRole('button', { name: /^Show \d+ more/ }).tap()
  const menu = page.getByRole('button', { name: 'Open menu' })
  const search = page.getByRole('button', { name: 'Search', exact: true })
  const before = [await menu.boundingBox(), await search.boundingBox()]
  expect(before[0]!.y).toBeGreaterThanOrEqual(status)

  const scroll = () =>
    menu.evaluate((el) => {
      let box = el.parentElement!
      while (getComputedStyle(box).overflowY !== 'auto') box = box.parentElement!
      box.scrollTop = box.scrollHeight
      return box.scrollTop
    })
  // The page grows as the rest of the tasks unfold.
  await expect.poll(scroll).toBeGreaterThan(300)
  expect([await menu.boundingBox(), await search.boundingBox()]).toEqual(before)
  await search.tap()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await menu.tap()
  await expect(page.getByRole('complementary')).toBeInViewport()
})

test('a task ticked by mistake comes back, and Completed is clear of the phone’s own buttons', async ({ page, request }) => {
  for (let n = 1; n <= 20; n++) await request.post('/api/tasks', { data: { text: `Errand ${n}` } })
  const buttons = 48
  const phone = await page.context().newCDPSession(page)
  await phone.send('Emulation.setSafeAreaInsetsOverride', { insets: { bottom: buttons } })
  await page.goto('/tasks')
  const errand = page.getByRole('listitem').filter({ has: page.getByText('Errand 7', { exact: true }) })
  await errand.getByRole('button', { name: 'Mark done' }).tap()
  await expect(page.getByText('Done: Errand 7')).toBeVisible()
  await expect(errand).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo' }).tap()
  await expect(errand.getByRole('button', { name: 'Mark done' })).toBeVisible()

  const completed = page.getByRole('button', { name: 'Completed' })
  await completed.evaluate((el) => {
    let box = el.parentElement!
    while (getComputedStyle(box).overflowY !== 'auto') box = box.parentElement!
    box.scrollTop = box.scrollHeight
  })
  const { y, height } = (await completed.boundingBox())!
  expect(y + height).toBeLessThan(915 - buttons)
  await completed.tap()
  await expect(completed.locator('..').locator('..').getByText('Nothing completed yet')).toBeVisible()
})

for (const side of ['left', 'right'] as const) {
  test(`tilted with the phone’s buttons on the ${side}, the whole menu can be reached`, async ({ page }) => {
    const [width, height, buttons, status] = [915, 412, 48, 24]
    await page.setViewportSize({ width, height })
    const phone = await page.context().newCDPSession(page)
    await phone.send('Emulation.setSafeAreaInsetsOverride', { insets: { [side]: buttons, top: status } })
    await page.goto('/tasks')
    const menu = page.getByRole('complementary')
    const clear = async (name: string) => {
      const button = menu.getByRole('button', { name, exact: true })
      await button.scrollIntoViewIfNeeded()
      const box = (await button.boundingBox())!
      expect(box.x).toBeGreaterThanOrEqual(side === 'left' ? buttons : 0)
      const edge = (await menu.boundingBox())!
      expect(box.x + box.width).toBeLessThanOrEqual(edge.x + edge.width)
      expect(box.y).toBeGreaterThanOrEqual(status)
      expect(box.y + box.height).toBeLessThanOrEqual(height)
      return button
    }
    await (await clear('Settings')).tap()
    await expect(page).toHaveURL(/\/settings/)
    await (await clear('Show the sidebar')).tap()
    await clear('Shrink the sidebar to icons')
    await (await clear('Trash')).tap()
    await expect(page).toHaveURL(/view=trash/)
  })
}

test('saving a shared page has its button clear of the phone’s own', async ({ page }) => {
  const phone = await page.context().newCDPSession(page)
  await phone.send('Emulation.setSafeAreaInsetsOverride', { insets: { bottom: 48 } })
  await page.route('**/api/clip/look', (route) => route.fulfill({ json: { title: 'Kettles', file: null, size: null } }))
  await page.goto('/clip?url=https://kettles.example/')
  const { y, height } = (await page.getByRole('button', { name: 'Save page' }).boundingBox())!
  expect(y + height).toBeLessThan(915 - 48)
})

test('holding a finger on a picture in a note offers to save it', async ({ page, request }) => {
  const id = await createNote(request, 'Paint colours', 'For the hall.')
  const picture = await page.screenshot()
  const added = await request.post(`/api/items/${id}/attachments`, {
    multipart: { files: { name: 'hall.png', mimeType: 'image/png', buffer: picture } },
  })
  const [{ url }] = await added.json()
  await request.patch(`/api/items/${id}`, { data: { body_html: `<p>For the hall.</p><img src="${url}">` } })
  await page.goto(`/?item=${id}`)
  const box = (await page.locator('.ProseMirror img').boundingBox())!
  const finger = { x: box.x + box.width / 2, y: box.y + 100 }
  const phone = await page.context().newCDPSession(page)
  const save = page.getByRole('menuitem', { name: 'Save picture' })
  // A scroll that starts on the picture isn't a hold.
  await phone.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [finger] })
  await phone.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: [{ ...finger, y: finger.y - 40 }] })
  await page.waitForTimeout(700)
  await phone.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  await expect(save).toHaveCount(0)

  await phone.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: [finger] })
  await expect(save).toBeVisible()
  await phone.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] })
  const saved = page.waitForEvent('download')
  await save.tap()
  expect((await saved).suggestedFilename()).toBe('hall.png')
})

test('a notification sits beside the + button, which folds to make room', async ({ page, request }) => {
  await request.post('/api/tasks', { data: { text: 'Water the beans' } })
  await page.goto('/tasks')
  const add = page.locator('[data-add-button]')
  const wide = (await add.boundingBox())!
  expect(wide.width).toBeGreaterThan(80)

  const task = page.getByRole('listitem').filter({ has: page.getByText('Water the beans', { exact: true }) })
  await task.getByRole('button', { name: 'Mark done' }).tap()
  const toast = page.locator('[data-sonner-toast]')
  await expect(toast).toBeVisible()
  await expect.poll(async () => (await add.boundingBox())!.width).toBe(44)
  await expect(page.getByRole('button', { name: 'Add something else' })).toBeHidden()
  await expect
    .poll(async () => {
      const [t, a] = [(await toast.boundingBox())!, (await add.boundingBox())!]
      return [Math.round(a.x - t.x - t.width), Math.round(t.y + t.height - a.y - a.height), Math.round(t.height)]
    })
    .toEqual([10, 0, 44])

  await expect(toast).toBeHidden({ timeout: 10_000 })
  await expect.poll(async () => (await add.boundingBox())!.width).toBe(wide.width)
})
