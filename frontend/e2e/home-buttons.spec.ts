import { expect, test, type Page } from '@playwright/test'

test.use({ viewport: { width: 412, height: 915 }, hasTouch: true, isMobile: true })
test.afterEach(async ({ request }) => {
  await request.put('/api/settings/home-buttons', { data: {} })
})

const places = (page: Page) => page.getByRole('navigation', { name: 'Places' })
const saved = (page: Page) => page.waitForResponse((r) => r.url().endsWith('/api/settings/home-buttons') && r.ok())

test('buttons are taken off, added and put back to the usual ones, on Home itself', async ({ page }) => {
  await page.goto('/home')
  const links = places(page).getByRole('link')
  await expect(links).toHaveText(['Tasks', 'Email', 'Calendar', 'Notes', 'Plants', 'Cooking', 'Money', 'Habits'])
  await page.getByRole('button', { name: 'Edit buttons' }).click()
  await expect(links).toHaveCount(0)
  for (const name of ['Take Money off Home', 'Put Journal on Home']) {
    const done = saved(page)
    await page.getByRole('button', { name }).click()
    await done
  }
  await page.getByRole('button', { name: 'Done' }).click()
  const mine = ['Tasks', 'Email', 'Calendar', 'Notes', 'Plants', 'Cooking', 'Habits', 'Journal']
  await expect(links).toHaveText(mine)
  await page.reload()
  await expect(links).toHaveText(mine)

  await page.getByRole('button', { name: 'Edit buttons' }).click()
  await page.getByRole('button', { name: 'Reset' }).click()
  await expect(page.getByRole('button', { name: 'Take Money off Home' })).toBeVisible()
  // Going somewhere else ends it.
  await page.goto('/tasks')
  await page.goBack()
  await expect(links).toHaveCount(8)
})

test('a button is dragged, or moved with the arrow keys, to another place', async ({ page }) => {
  await page.goto('/home')
  await page.getByRole('button', { name: 'Edit buttons' }).click()
  const tile = (name: string) => page.getByRole('button', { name: new RegExp(`^Move ${name}`) })
  await tile('Money').scrollIntoViewIfNeeded()
  await page.waitForTimeout(600)
  const [from, to] = [(await tile('Money').boundingBox())!, (await tile('Tasks').boundingBox())!]
  const finger = await page.context().newCDPSession(page)
  const touch = (type: string, x?: number, y?: number) =>
    finger.send('Input.dispatchTouchEvent', { type: type as 'touchStart', touchPoints: x === undefined ? [] : [{ x, y: y! }] })
  await touch('touchStart', from.x + 40, from.y + 40)
  for (let i = 1; i <= 8; i++) await touch('touchMove', from.x + 40 + ((to.x - from.x) * i) / 8, from.y + 40 + ((to.y - from.y) * i) / 8)
  const dropped = saved(page)
  await touch('touchEnd')
  await dropped
  const after = saved(page)
  await tile('Money').press('ArrowRight')
  await after
  await page.getByRole('button', { name: 'Done' }).click()
  await expect(places(page).getByRole('link')).toHaveText(['Tasks', 'Money', 'Email', 'Calendar', 'Notes', 'Plants', 'Cooking', 'Habits'])
})
