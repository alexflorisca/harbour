import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/** Two lists, and enough on one that it is longer than the screen. Returns what takes it all away again. */
async function seed(request: APIRequestContext) {
  const add = async (data: object) => (await (await request.post('/api/tasks', { data })).json()).id as string
  const made: string[] = []
  made.push(await add({ text: 'buy a lampshade', list: 'House' }))
  const parent = await add({ text: 'fix the gutter', list: 'Personal' })
  made.push(parent, await add({ text: 'find the ladder', parent_id: parent }))
  for (let i = 0; i < 30; i++)
    made.push(await add({ text: `read chapter ${i}`, list: 'Personal', due: new Date().toLocaleDateString('sv') }))
  return { parent, sub: made[2], clear: async () => void (await Promise.all(made.map((id) => request.delete(`/api/tasks/${id}`)))) }
}
const on = (page: Page) => {
  const main = page.locator('main', { has: page.getByPlaceholder(/^New task/) })
  return {
    list: (name: string) => main.getByRole('button', { name: new RegExp(`^${name}`) }),
    task: (text: string) => main.getByRole('button', { name: text, exact: true }),
  }
}
const middle = async (l: ReturnType<ReturnType<typeof on>['list']>) => {
  const b = (await l.boundingBox())!
  return { x: b.x + b.width / 2, y: b.y + b.height / 2 }
}
const listOf = async (request: APIRequestContext, id: string) =>
  (await (await request.get('/api/tasks')).json()).find((t: { id: string }) => t.id === id)?.list

test.describe('with a mouse', () => {
  test.use({ viewport: { width: 1280, height: 800 } })

  test('a task dropped on a list moves there with what is under it, and Undo takes it back', async ({ page, request }) => {
    const { parent, sub, clear } = await seed(request)
    await page.goto('/tasks?list=Personal')
    const { list, task } = on(page)
    // Undated, so it's below everything for today, and the lists are out of sight.
    await task('fix the gutter').scrollIntoViewIfNeeded()
    await expect(list('House')).not.toBeInViewport()
    const from = await middle(task('fix the gutter'))
    await page.mouse.move(from.x, from.y)
    await page.mouse.down()
    await page.mouse.move(from.x + 20, from.y - 20, { steps: 3 })
    await expect(list('House')).toBeInViewport()
    await page.waitForTimeout(350) // The lists have come down.
    const to = await middle(list('House'))
    await page.mouse.move(to.x, to.y, { steps: 8 })
    if (process.env.SHOTS) await page.waitForTimeout(300).then(() => page.screenshot({ path: `${process.env.SHOTS}/desktop.png` }))
    await page.mouse.up()

    await expect(task('fix the gutter')).toHaveCount(0)
    await expect(page.getByText('Moved to House')).toBeVisible()
    await expect.poll(() => listOf(request, parent)).toBe('House')
    expect(await listOf(request, sub)).toBe('House')
    await expect(list('House')).toHaveText('House3')
    // Letting go wasn't a tap on anything.
    await expect(page).toHaveURL(/list=Personal$/)

    await page.getByRole('button', { name: 'Undo' }).click()
    await expect(task('fix the gutter')).toBeAttached()
    await expect.poll(() => listOf(request, parent)).toBe('Personal')
    expect(await listOf(request, sub)).toBe('Personal')
    await clear()
  })

  test('letting go elsewhere, on its own list, or pressing Escape changes nothing', async ({ page, request }) => {
    const { clear } = await seed(request)
    const changes: string[] = []
    page.on('request', (r) => r.method() === 'PATCH' && changes.push(r.url()))
    await page.goto('/tasks')
    const { list, task } = on(page)
    const from = await middle(task('read chapter 3'))
    const drag = async (to: { x: number; y: number }) => {
      await page.mouse.move(from.x, from.y)
      await page.mouse.down()
      await page.mouse.move(to.x, to.y, { steps: 6 })
    }
    await drag({ x: from.x + 60, y: from.y + 60 })
    await page.mouse.up()
    await expect(page.locator('[data-lifted]')).toHaveCount(0)
    await drag(await middle(list('Personal')))
    await page.mouse.up()
    await expect(page.locator('[data-lifted]')).toHaveCount(0)
    await drag(await middle(list('House')))
    await page.keyboard.press('Escape')
    await page.mouse.up()
    await expect(page.locator('[data-lifted]')).toHaveCount(0)
    await expect(page).toHaveURL(/\/tasks$/)
    expect(changes).toEqual([])
    // One the server won't take goes back.
    await page.route('**/api/tasks/*', (route) =>
      route.request().method() === 'PATCH' ? route.fulfill({ status: 500, json: { detail: 'No' } }) : route.fallback(),
    )
    await drag(await middle(list('House')))
    await page.mouse.up()
    await expect.poll(() => changes.length).toBe(1)
    await expect(list('House')).toHaveText('House1')
    await expect(page.getByText('Moved to House')).toHaveCount(0)
    await expect(page.locator('[data-lifted]')).toHaveCount(0)
    // And a click still opens it.
    await task('read chapter 3').click()
    await expect(page.getByRole('dialog', { name: 'read chapter 3' })).toBeVisible()
    await clear()
  })
})

test.describe('with a finger', () => {
  test.use({ viewport: { width: 390, height: 800 }, hasTouch: true, isMobile: true })

  test('holding a task picks it up, and moving sooner scrolls', async ({ page, request }) => {
    const { parent, clear } = await seed(request)
    await page.goto('/tasks?list=Personal')
    const { list, task } = on(page)
    await task('fix the gutter').scrollIntoViewIfNeeded()
    const cdp = await page.context().newCDPSession(page)
    const touch = (type: string, at?: { x: number; y: number }) =>
      cdp.send('Input.dispatchTouchEvent', { type: type as 'touchStart', touchPoints: at ? [at] : [] })
    const from = await middle(task('fix the gutter'))

    await touch('touchStart', from)
    for (let i = 1; i <= 5; i++) await touch('touchMove', { x: from.x, y: from.y + i * 20 })
    await page.waitForTimeout(450)
    await expect(page.locator('[data-lifted]')).toHaveCount(0)
    await touch('touchEnd')

    await task('fix the gutter').scrollIntoViewIfNeeded()
    await page.waitForTimeout(400) // Any glide has ended.
    const again = await middle(task('fix the gutter'))
    await touch('touchStart', again)
    await expect(page.locator('[data-lifted]')).toHaveCount(2)
    await page.waitForTimeout(350)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/phone-lift.png` })
    const to = await middle(list('House'))
    for (let i = 1; i <= 8; i++)
      await touch('touchMove', { x: again.x + ((to.x - again.x) * i) / 8, y: again.y + ((to.y - again.y) * i) / 8 })
    if (process.env.SHOTS) await page.waitForTimeout(300).then(() => page.screenshot({ path: `${process.env.SHOTS}/phone-over.png` }))
    await touch('touchEnd')
    await expect(task('fix the gutter')).toHaveCount(0)
    await expect.poll(() => listOf(request, parent)).toBe('House')
    await expect(page).toHaveURL(/list=Personal$/)
    await clear()
  })
})
