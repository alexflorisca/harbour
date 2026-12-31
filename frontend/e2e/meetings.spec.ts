import { expect, test, type Page } from '@playwright/test'

// Transcribing an online meeting from its event. The event is pretended, and so are the microphone and what is shared.

const HOUR = 3600_000

async function pretendMeeting(page: Page, inMs: number) {
  const start = new Date(Date.now() + inMs)
  const event = {
    id: 'call', account_id: '', title: 'Kitchen plans', all_day: false, start: start.toISOString(), end: new Date(+start + HOUR).toISOString(),
    location: null, link: null, meeting: true, attendees: ['Sam Reed'], call_url: 'https://teams.microsoft.com/l/meetup-join/1',
    editable: true, repeats: false, guests: 1,
  }
  await page.route('**/api/settings', async (r) => r.fulfill({ json: { ...(await (await r.fetch()).json()), transcription: true } }))
  await page.route('**/api/calendar/event?*', (r) =>
    r.fulfill({
      json: {
        ...event, people: [{ name: 'Sam Reed', email: 'sam@example.com', answer: 'yes' }], invited_by: 'Sam Reed', my_answer: null,
        notes: [{ text: 'Paint, tiles and the worktop.\n'.repeat(12) }], files: [], calendar: 'Personal', note: null, source: null, related: null,
      },
    }),
  )
  let planned: string[] = []
  await page.route('**/api/meetings/planned', (r) => {
    // The tests' server has transcription off, so it refuses plans.
    if (r.request().method() === 'PUT') planned = r.request().postDataJSON().on ? [r.request().postDataJSON().event_id] : []
    return r.fulfill({ json: { events: planned } })
  })
  const made: { title: string; event: { id: string } }[] = []
  await page.route('**/api/meetings', async (r) => {
    made.push(r.request().postDataJSON())
    const note = await page.request.post('/api/items', { data: { title: event.title } })
    await r.fulfill({ status: 201, json: await note.json() })
  })
  await page.goto('/calendar?event=call')
  return { made, event, sheet: page.getByRole('dialog', { name: event.title }) }
}

test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }))

const setup = (page: Page) => page.getByRole('dialog', { name: 'Transcribe a meeting' })

test('one press on an event about to start makes its note and records', async ({ page }) => {
  const { made, sheet } = await pretendMeeting(page, 5 * 60_000)
  await expect(sheet.getByRole('link', { name: 'Join Teams' })).toBeVisible()
  await sheet.getByRole('button', { name: 'Transcribe' }).click()
  await expect(page.getByRole('button', { name: /^Stop/ })).toBeVisible()
  await expect(setup(page)).toBeHidden()
  await expect(sheet).toBeHidden()
  await expect(page).toHaveURL(/item=/)
  expect(made).toEqual([expect.objectContaining({ title: 'Kitchen plans', event: expect.objectContaining({ id: 'call' }) })])
})

test('changing your mind about what to share asks instead', async ({ page }) => {
  await page.addInitScript(() => {
    navigator.mediaDevices.getDisplayMedia = () => Promise.reject(new DOMException('', 'NotAllowedError'))
  })
  const { made, sheet } = await pretendMeeting(page, 5 * 60_000)
  await sheet.getByRole('button', { name: 'Transcribe' }).click()
  await expect(setup(page).getByRole('button', { name: 'Start recording' })).toBeEnabled()
  expect(made).toEqual([])
})

test('days ahead it is planned, which can be called off', async ({ page }) => {
  const { made, sheet } = await pretendMeeting(page, 48 * HOUR)
  const transcribe = sheet.getByRole('button', { name: 'Transcribe' })
  await transcribe.click()
  await expect(sheet.getByText('Transcribed when it starts.')).toBeVisible()
  await expect(transcribe).toBeHidden()
  await page.waitForTimeout(500)
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/planned.png` })
  await page.reload()
  await expect(sheet.getByText('Transcribed when it starts.')).toBeVisible()
  await sheet.getByRole('button', { name: 'Cancel' }).click()
  await expect(transcribe).toBeVisible()
  expect(made).toEqual([])
})

test('the Mac app has a planned meeting recorded when it starts, unless it was moved', async ({ page, context }) => {
  await page.addInitScript(() => {
    const w = window as unknown as Record<string, unknown>
    const sent: Record<string, unknown>[] = []
    Object.assign(w, {
      harbourMac: { meetings: 2 },
      sent,
      webkit: {
        messageHandlers: {
          recall: {
            postMessage: (m: Record<string, unknown>) => {
              sent.push(m)
              if (m.type === 'callStart')
                setTimeout(() => window.dispatchEvent(new CustomEvent('harbour:call', { detail: { state: 'started', item: m.item } })))
            },
          },
        },
      },
    })
  })
  const { made, event } = await pretendMeeting(page, -60_000)
  const later = new Date(Date.now() + 2 * HOUR).toISOString()
  let start = later
  await context.route('**/api/meetings/today*', (r) =>
    r.fulfill({ json: { meetings: [{ ...event, start, end: new Date(Date.parse(start) + HOUR).toISOString(), recorded: false, planned: true }] } }),
  )
  await page.goto('/home')
  const told = () => page.evaluate(() => (window as unknown as { sent: { meetings?: { planned: boolean }[] }[] }).sent.some((m) => m.meetings?.[0]?.planned))
  await expect.poll(told).toBe(true)
  const begin = () => page.evaluate(() => window.dispatchEvent(new CustomEvent('harbour:begin-meeting', { detail: 'call' })))
  await begin()
  await page.waitForTimeout(500)
  expect(made).toEqual([])
  start = event.start
  // Told to look again, it passes on the new time.
  await page.evaluate(() => window.dispatchEvent(new CustomEvent('harbour:check-meetings')))
  const lastTold = () =>
    page.evaluate(() => (window as unknown as { sent: { meetings?: { start: string }[] }[] }).sent.findLast((m) => m.meetings)?.meetings?.[0]?.start)
  await expect.poll(lastTold).toBe(event.start)
  await begin()
  await expect(page.getByRole('button', { name: /^Stop/ })).toBeVisible()
  expect(made).toEqual([expect.objectContaining({ title: 'Kitchen plans', by_itself: true })])
})

test('turning on notifications from an event brings the offer when the meeting is near', async ({ page, context }) => {
  await page.addInitScript(() => {
    const w = window as unknown as { told: string[] }
    w.told = []
    class Pretend {
      static permission = 'default'
      static requestPermission = async () => (Pretend.permission = 'granted')
      close() {}
      constructor(title: string) {
        w.told.push(title)
      }
    }
    Object.defineProperty(window, 'Notification', { value: Pretend })
  })
  await page.clock.install()
  const { sheet, event } = await pretendMeeting(page, 10 * 60_000)
  await context.route('**/api/meetings/today*', (r) => r.fulfill({ json: { meetings: [{ ...event, recorded: false }] } }))
  await page.reload()
  await sheet.getByRole('button', { name: 'Turn on notifications' }).click()
  await expect(sheet.getByText('a minute before')).toBeHidden()
  const told = () => page.evaluate(() => (window as unknown as { told: string[] }).told)
  await page.clock.runFor(8 * 60_000)
  expect(await told()).toEqual([])
  await page.clock.runFor(60_000)
  await expect.poll(told).toEqual(['Kitchen plans'])
})

test('the buttons can be reached with the arrow keys', async ({ page }) => {
  const { sheet } = await pretendMeeting(page, 48 * HOUR)
  const transcribe = sheet.getByRole('button', { name: 'Transcribe' })
  await expect(transcribe).toBeVisible()
  for (let i = 0; i < 8 && !(await transcribe.evaluate((b) => b === document.activeElement)); i++) await page.keyboard.press(i % 2 ? 'ArrowRight' : 'ArrowDown')
  await expect(transcribe).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(sheet.getByText('Transcribed when it starts.')).toBeVisible()
  await sheet.getByRole('button', { name: 'Cancel' }).click()
})

for (const [width, height] of [[1280, 560], [390, 844]])
  test(`an event is in the middle of a wide window, ${width}px wide`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    const { sheet } = await pretendMeeting(page, 48 * HOUR)
    await expect(sheet.getByText('Personal')).toBeVisible()
    await page.waitForTimeout(700)
    if (process.env.SHOTS) {
      await page.screenshot({ path: `${process.env.SHOTS}/event-${width}.png` })
      await sheet.getByText('Personal').scrollIntoViewIfNeeded()
      await sheet.locator('.overflow-y-auto').evaluate((e) => e.scrollBy(0, 60))
      await page.screenshot({ path: `${process.env.SHOTS}/event-${width}-scrolled.png` })
    }
    const box = (await sheet.boundingBox())!
    if (width === 390) return expect(box.width).toBe(width)
    expect(Math.abs(box.x + box.width / 2 - width / 2)).toBeLessThan(2)
    expect(Math.abs(box.y + box.height / 2 - height / 2)).toBeLessThan(2)
  })
