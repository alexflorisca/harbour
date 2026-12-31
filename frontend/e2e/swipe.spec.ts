import { expect, test, type Page } from '@playwright/test'

test.use({ viewport: { width: 412, height: 915 }, hasTouch: true, isMobile: true })

const id = '18c1f0a2b3c4d5e6'
const list = {
  id,
  subject: 'Spring news from the boatyard',
  sender: 'The Boatyard',
  address: 'news@example.com',
  at: new Date().toISOString(),
  starred: false,
  later: false,
  account_id: 'main',
  link: `https://mail.google.com/mail/u/0/#all/${id}`,
}

/** Slides a finger down the screen from `top`, far enough to close a sheet. */
async function slideDown(page: Page, top: number) {
  const phone = await page.context().newCDPSession(page)
  // A phone is slower than this computer, which is when a late close shows.
  await phone.send('Emulation.setCPUThrottlingRate', { rate: 4 })
  const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', y?: number) =>
    phone.send('Input.dispatchTouchEvent', { type, touchPoints: y === undefined ? [] : [{ x: 200, y }] })
  await touch('touchStart', top)
  for (let y = 20; y <= 300; y += 20) await touch('touchMove', top + y)
  await touch('touchEnd')
}

/** A pretended inbox with one email in it. `html` is what the email says. */
async function pretendEmail(page: Page, html = '<p>The slipway opens again on Monday.</p>'.repeat(30)) {
  await page.route('**/api/mail', (r) =>
    r.fulfill({
      json: {
        granted: true,
        can_act: true,
        refreshed_at: list.at,
        later: [],
        new: [],
        feed: [],
        paper: [],
        important: [
          {
            ...list,
            box: 'important',
            snippet: 'The slipway opens again',
            senders: ['The Boatyard'],
            count: 1,
            unread: false,
            answered: false,
            attachments: false,
            dealt_with: false,
          },
        ],
      },
    }),
  )
  await page.route(`**/api/mail/threads/${id}`, (r) =>
    r.fulfill({
      json: {
        ...list,
        can_act: true,
        in_inbox: true,
        waiting: false,
        trashed: false,
        spam: false,
        labels: [],
        messages: [
          {
            id: 'm1',
            from: 'The Boatyard',
            address: list.address,
            to: 'me',
            at: list.at,
            text: '',
            html,
            files: [],
            mine: false,
            unread: false,
            answer: { to: [], others: [] },
          },
        ],
      },
    }),
  )
}

/** The open email, once it's fully up: its foot at the bottom of the screen. */
async function openEmail(page: Page) {
  const email = page.getByRole('dialog', { name: list.subject })
  await expect(email.frameLocator('iframe').getByText('The slipway').first()).toBeVisible()
  await expect
    .poll(async () => {
      const box = (await email.boundingBox())!
      return Math.round(box.y + box.height)
    })
    .toBe(915)
  return email
}

/** Moves a finger from the middle of the open email by `x` and `y`, and keeps it there until `lift`. */
async function drag(page: Page, x: number, y = 0) {
  const phone = await page.context().newCDPSession(page)
  const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', at?: { x: number; y: number }) =>
    phone.send('Input.dispatchTouchEvent', { type, touchPoints: at ? [at] : [] })
  const from = { x: 206, y: 500 }
  await touch('touchStart', from)
  for (let i = 1; i <= 15; i++) await touch('touchMove', { x: from.x + (x * i) / 15, y: from.y + (y * i) / 15 })
  // Held still, so it isn't a flick.
  await page.waitForTimeout(120)
  return { lift: () => touch('touchEnd') }
}

test('an email slid down doesn’t show again as it closes', async ({ page }) => {
  await pretendEmail(page)
  await page.goto('/email')
  await page.getByText(list.subject).first().tap()
  const email = page.getByRole('dialog', { name: list.subject })
  await expect(email.frameLocator('iframe').getByText('The slipway').first()).toBeVisible()
  const box = async () => (await email.boundingBox())!
  // Fully up: its foot is at the bottom of the screen.
  await expect.poll(async () => Math.round((await box()).y + (await box()).height)).toBe(915)

  // Where the sheet is in every frame drawn, until it's gone.
  await email.evaluate((el) => {
    const tops: number[] = []
    Object.assign(window, { tops })
    const look = () => {
      if (!el.isConnected) return
      tops.push(Math.round(el.getBoundingClientRect().top))
      requestAnimationFrame(look)
    }
    look()
  })
  await slideDown(page, (await box()).y + 14)
  await expect(email).toHaveCount(0)

  const tops = await page.evaluate(() => (window as unknown as { tops: number[] }).tops)
  expect(Math.max(...tops)).toBeGreaterThan(300)
  // Only ever downwards.
  expect(tops).toEqual(tops.toSorted((a, b) => a - b))
})

test('the add sheet slid down opens again in its place', async ({ page }) => {
  await page.goto('/tasks')
  const sheet = page.locator('[aria-label="New"][role=dialog]')
  const foot = async () => {
    const box = await sheet.boundingBox()
    return box && Math.round(box.y + box.height)
  }
  for (let time = 0; time < 2; time++) {
    await page.getByRole('button', { name: 'Add something else' }).tap()
    await expect.poll(foot).toBe(915)
    await slideDown(page, (await sheet.boundingBox())!.y + 14)
    await expect(page.getByRole('button', { name: 'Add something else' })).toHaveAttribute('aria-expanded', 'false')
    await expect.poll(foot).not.toBe(915)
  }
})

test('a sheet closed with its button slides down, then is gone', async ({ page }) => {
  await page.goto('/contacts')
  await page.getByRole('button', { name: 'New contact' }).tap()
  const sheet = page.getByRole('dialog', { name: 'New contact' })
  const panel = await sheet.elementHandle()
  await expect.poll(async () => Math.round((await sheet.boundingBox())!.y + (await sheet.boundingBox())!.height)).toBe(915)
  const top = (await sheet.boundingBox())!.y
  const tops = panel!.evaluate(
    (el) =>
      new Promise<number[]>((done) => {
        const seen: number[] = []
        const look = () => {
          if (!el.isConnected) return done(seen)
          seen.push(Math.round(el.getBoundingClientRect().top))
          requestAnimationFrame(look)
        }
        look()
      }),
  )
  await sheet.getByRole('button', { name: 'Cancel' }).tap()
  // Out of the way of taps and screen readers at once, while it's still leaving.
  await expect(sheet).toHaveCount(0)
  const seen = await tops
  expect(seen).toEqual(seen.toSorted((a, b) => a - b))
  expect(Math.max(...seen)).toBeGreaterThan(top + 100)
})

for (const [where, address] of [
  ['on the Email page', `/email?open=${id}`],
  ['over another page', `/tasks?mail=${id}`],
])
  test(`an open email ${where} slid right is archived, and slid left asks when it comes back`, async ({ page }) => {
    const archived: string[][] = []
    const kept: unknown[] = []
    await pretendEmail(page)
    await page.route('**/api/mail/archive', (r) => {
      archived.push(r.request().postDataJSON().threads)
      return r.fulfill({ json: { archived: 1 } })
    })
    await page.route(`**/api/mail/threads/${id}/later`, (r) => {
      kept.push(r.request().postDataJSON())
      return r.fulfill({ json: {} })
    })
    await page.goto(address)
    const email = await openEmail(page)
    const left = async () => Math.round((await email.boundingBox())!.x)

    // Not far enough: it comes back, and nothing happens.
    await (await drag(page, 80)).lift()
    await expect.poll(left).toBe(0)
    // A crooked scroll isn't a slide.
    const scrolling = await drag(page, 110, -100)
    expect(await left()).toBe(0)
    await scrolling.lift()

    const later = await drag(page, -200)
    expect(await left()).toBe(-200)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/later.png` })
    await later.lift()
    const menu = page.getByRole('menu', { name: 'Reply later' })
    await expect(menu).toBeVisible()
    expect(await left()).toBe(0)
    if (process.env.SHOTS) await page.waitForTimeout(400)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/later-menu.png` })
    expect(kept).toEqual([])
    await page.keyboard.press('Escape')
    await expect(menu).toHaveCount(0)
    expect(archived).toEqual([])

    // Where it is in every frame drawn, until it's gone.
    const lefts = (await email.elementHandle())!.evaluate(
      (el) =>
        new Promise<number[]>((done) => {
          const seen: number[] = []
          const look = () => {
            if (!el.isConnected) return done(seen)
            seen.push(Math.round(el.getBoundingClientRect().left))
            requestAnimationFrame(look)
          }
          look()
        }),
    )
    const archive = await drag(page, 200)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/archive.png` })
    await archive.lift()
    await expect(email).toHaveCount(0)
    await expect.poll(() => archived).toEqual([[id]])
    const seen = await lefts
    // Only ever to the right, and all the way off.
    expect(seen).toEqual(seen.toSorted((a, b) => a - b))
    expect(Math.max(...seen)).toBeGreaterThanOrEqual(411)
  })

test('an open email stays put while an answer is written, or when what’s under the finger scrolls sideways', async ({ page }) => {
  await pretendEmail(page, '<p>The slipway opens again.</p><div style="overflow-x:auto"><div style="width:3000px;height:900px">Tides</div></div>')
  await page.goto(`/email?open=${id}`)
  const email = await openEmail(page)
  const left = async () => Math.round((await email.boundingBox())!.x)
  const wide = await email
    .frameLocator('iframe')
    .getByText('Tides')
    .evaluate((el) => el.parentElement!.scrollWidth > el.parentElement!.clientWidth)
  expect(wide).toBe(true)
  const over = await drag(page, 200)
  expect(await left()).toBe(0)
  await over.lift()

  await email.getByRole('button', { name: 'Reply', exact: true }).tap()
  await expect(email.getByRole('button', { name: 'Archive' })).toHaveCount(0)
  const writing = await drag(page, 200)
  expect(await left()).toBe(0)
  await writing.lift()
  await expect(email).toBeVisible()
})
