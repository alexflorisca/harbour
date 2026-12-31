import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

// Today's tasks against a full calendar, which is pretended, and the question about an old task.

test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

const pad = (n: number) => String(n).padStart(2, '0')
const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const today = new Date()
const DAY = iso(today)
const TOMORROW = iso(new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1))

const shot = async (page: Page, name: string) => {
  if (!process.env.SHOTS) return
  await page.waitForTimeout(1200)
  await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` })
}

/** Other tests leave tasks behind, and these are about how many there are. */
const clear = async (request: APIRequestContext) => {
  for (const t of await (await request.get('/api/tasks')).json()) await request.delete(`/api/tasks/${t.id}`)
}
test.beforeEach(({ request }) => clear(request))
test.afterEach(({ request }) => clear(request))

test('a full day suggests what fits, and moves the rest only when asked', async ({ page, request }) => {
  for (const text of [
    'Write up the survey',
    'Call the plumber',
    'Clean out the shed',
    'Pay the window cleaner',
    'Buy a birthday card',
    'Plan the garden',
  ])
    await request.post('/api/tasks', { data: { text, due: DAY } })
  const event = (id: string, title: string, start: string, end: string) => ({
    id,
    title,
    all_day: false,
    start: `${DAY}T${start}:00`,
    end: `${DAY}T${end}:00`,
    location: null,
    link: null,
  })
  await page.route('**/api/calendar/today', (route) =>
    route.fulfill({
      json: {
        connected: true,
        events: [
          event('1', 'Site visit', '10:30', '13:00'),
          event('2', 'Workshop', '13:30', '17:30'),
          event('3', 'Dinner with Sam', '18:30', '20:30'),
        ],
      },
    }),
  )
  await page.clock.setSystemTime(new Date(`${DAY}T09:05:00`))
  await page.goto('/')
  const list = page.getByRole('region', { name: 'Most important today' })
  await expect(list.getByRole('heading')).toHaveText('6 tasks for today. These 3 fit around your calendar.')
  await expect(page.getByText('You have time now to call the plumber.')).toBeVisible()
  await expect(list.getByRole('button', { name: 'Show 3 more' })).toBeVisible()
  await shot(page, 'home')
  const due = async () =>
    Object.fromEntries((await (await request.get('/api/tasks')).json()).map((t: { text: string; due: string }) => [t.text, t.due]))
  const before = await due()
  expect(new Set(Object.values(before))).toEqual(new Set([DAY]))

  await list.getByRole('button', { name: 'Move the other 3 to tomorrow' }).tap()
  await expect(list.getByRole('heading')).toHaveText('3 tasks for today')
  expect(await due()).toEqual({
    ...before,
    'Write up the survey': TOMORROW,
    'Clean out the shed': TOMORROW,
    'Plan the garden': TOMORROW,
  })
  await page.getByRole('button', { name: 'Undo' }).tap()
  await expect(list.getByRole('heading')).toHaveText('6 tasks for today. These 3 fit around your calendar.')
  expect(await due()).toEqual(before)
})

test('an old task is asked about once, and can be broken into steps', async ({ page, request }) => {
  const { id } = await (await request.post('/api/tasks', { data: { text: 'Sort out the loft' } })).json()
  let old: object | null = { id, since: '2026-10-14' }
  await page.route('**/api/tasks/old', (route) => route.fulfill({ json: old }))
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), ai: true } })
  })
  const steps = ['Fill one box by the hatch', 'Decide what goes to charity', 'Book a slot at the tip']
  await page.route(`**/api/tasks/${id}/steps`, (route) => route.fulfill({ json: { steps } }))
  await page.goto('/tasks')
  await expect(page.getByRole('heading', { name: 'From a while ago' })).toBeVisible()
  await expect(page.getByText(/On your list since .*Still want to do it\?/)).toBeVisible()
  await page.getByText('Sort out the loft').scrollIntoViewIfNeeded()
  await shot(page, 'old')

  await page.getByRole('button', { name: 'Break it down' }).tap()
  const sheet = page.getByRole('dialog', { name: 'Break it down' })
  await expect(sheet.getByLabel('Edit')).toHaveCount(3)
  await shot(page, 'steps')
  await sheet.getByRole('checkbox').nth(1).uncheck()
  old = null
  await sheet.getByRole('button', { name: 'Add 2 steps' }).tap()
  await expect(sheet).toHaveCount(0)
  await expect(page.getByText('Still want to do it?')).toHaveCount(0)
  const made = (await (await request.get('/api/tasks')).json()).filter((t: { parent_id: string }) => t.parent_id === id)
  expect(made.map((t: { text: string }) => t.text).sort()).toEqual([steps[2], steps[0]].sort())
  await expect(page.getByRole('main').getByText(/Fill one box|Book a slot/)).toHaveText([steps[0], steps[2]])
  await shot(page, 'steps-added')
})
