import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

// Home as the day goes: what is still to come, habits, a birthday, and what was done. The calendar and contacts are pretended.

const pad = (n: number) => String(n).padStart(2, '0')
const iso = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
const today = new Date()
const plus = (n: number) => new Date(today.getFullYear(), today.getMonth(), today.getDate() + n)
const DAY = iso(today)

const shot = async (page: Page, name: string) => {
  if (!process.env.SHOTS) return
  await page.waitForTimeout(1200)
  await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` })
}

const clear = async (request: APIRequestContext) => {
  for (const done of ['', '?done=true'])
    for (const t of await (await request.get(`/api/tasks${done}`)).json()) await request.delete(`/api/tasks/${t.id}`)
  for (const h of await (await request.get(`/api/habits?since=${DAY}`)).json()) await request.delete(`/api/habits/${h.id}`)
}
test.beforeEach(({ request }) => clear(request))
test.afterEach(({ request }) => clear(request))

const event = (day: string, title: string, start: string, end: string, location: string | null = null) => ({
  id: title,
  title,
  all_day: false,
  start: `${day}T${start}:00`,
  end: `${day}T${end}:00`,
  location,
  link: null,
})

async function open(page: Page, time: string) {
  await page.route('**/api/calendar/today', (r) =>
    r.fulfill({
      json: {
        connected: true,
        events: [
          event(DAY, 'Team catch-up', '09:15', '10:00'),
          event(DAY, 'Dentist', '11:00', '11:45', 'Brook Dental, 2 Mill Lane'),
          event(DAY, 'Coffee with Sam', '14:30', '15:30'),
        ],
      },
    }),
  )
  await page.route('**/api/calendar/tomorrow', (r) =>
    r.fulfill({ json: { connected: true, events: [event(iso(plus(1)), 'School run', '08:30', '08:50')] } }),
  )
  await page.route('**/api/contacts/birthdays', (r) =>
    r.fulfill({
      json: [
        {
          id: 'c1',
          name: 'Priya Example',
          given: 'Priya',
          family: 'Example',
          emails: [],
          sent: 0,
          received: 0,
          birthday: iso(plus(3)).slice(5),
        },
      ],
    }),
  )
  await page.clock.setSystemTime(new Date(`${DAY}T${time}:00`))
  await page.goto('/')
}

test('a morning has its appointments, habits and a birthday, all within reach of the arrows', async ({ page, request }) => {
  await request.post('/api/tasks', { data: { text: 'Post the parcel', due: DAY } })
  for (const [name, time] of [
    ['Stretch', 'morning'],
    ['Read ten pages', 'evening'],
  ])
    await request.post('/api/habits', { data: { name, cue: '', per_week: 7, time } })
  await open(page, '08:40')
  await expect(page.getByText('Busy until 15:30, then the rest of the day is yours.')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Still to come today' }).getByRole('listitem')).toHaveText([
    '09:15Team catch-upin 35 minutes',
    '11:00DentistBrook Dental',
    '14:30Coffee with Sam',
  ])
  const habits = page.getByRole('region', { name: 'Habits' })
  await expect(habits.getByRole('button')).toHaveText(['Stretch'])
  await shot(page, 'morning')

  await expect(page.getByText('Priya Example’s birthday is on')).toBeVisible()

  // Every row, in the order they are read.
  const names = [/Team catch-up/, /Dentist/, /Coffee/, /Post the parcel/, /Stretch/, /Priya/]
  for (const name of names) {
    await page.keyboard.press('ArrowDown')
    await expect(page.locator(':focus')).toHaveAccessibleName(name)
  }

  await page.getByRole('button', { name: 'Buy a gift' }).click()
  await expect(page.getByText(/^Added “Buy a gift for Priya Example” for tomorrow/)).toBeVisible()
  await expect(page.getByRole('button', { name: 'Buy a gift' })).toHaveCount(0)
  const present = async () => (await (await request.get('/api/tasks')).json()).filter((t: { text: string }) => /Priya/.test(t.text))
  expect(await present()).toMatchObject([{ due: iso(plus(1)), text: 'Buy a gift for @Priya Example' }])
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(page.getByRole('button', { name: 'Buy a gift' })).toBeVisible()
  expect(await present()).toEqual([])

  await habits.getByRole('button', { name: 'Mark “Stretch” done' }).click()
  await expect(habits).toHaveCount(0)
  await expect(page.getByText('Stretch done.')).toBeVisible()
  await page.getByRole('listitem').filter({ hasText: 'Done: Stretch' }).getByRole('button', { name: 'Undo' }).click()
  await expect(habits.getByRole('button')).toHaveText(['Stretch'])
  await expect(page.getByText('Stretch done.')).toHaveCount(0)
})

test('an evening looks back, lets tasks wait and says how tomorrow starts', async ({ page, request }) => {
  for (const text of ['Book the car in', 'Tidy the shed']) await request.post('/api/tasks', { data: { text, due: DAY } })
  const { id } = await (await request.post('/api/tasks', { data: { text: 'Ring the plumber', due: DAY } })).json()
  await request.patch(`/api/tasks/${id}`, { data: { done: true } })
  await open(page, '19:20')
  await expect(page.getByText('Ring the plumber done, and the evening is yours.')).toBeVisible()
  await expect(page.getByText('Tomorrow starts with School run at 08:30.')).toBeVisible()
  await expect(page.getByText('2 tasks can wait.')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Most important today' })).toHaveCount(0)
  await shot(page, 'evening')

  await page.getByRole('button', { name: 'Move them to tomorrow' }).click()
  await expect(page.getByText('can wait.')).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo' }).click()

  // Opened to look at them, they can still all be moved.
  const waiting = page.getByRole('region', { name: 'Can wait' })
  await waiting.getByRole('button', { name: '2 tasks' }).click()
  await expect(waiting.getByRole('button', { name: /^Mark/ })).toHaveCount(2)
  await shot(page, 'evening-open')
  await waiting.getByRole('button', { name: '2 tasks' }).click()
  await expect(waiting.getByRole('button', { name: /^Mark/ })).toHaveCount(0)
  await waiting.getByRole('button', { name: '2 tasks' }).click()
  await waiting.getByRole('button', { name: 'Move them to tomorrow' }).click()
  await expect(waiting).toHaveCount(0)
  const due = (await (await request.get('/api/tasks')).json()).map((t: { due: string }) => t.due)
  expect(due).toEqual([iso(plus(1)), iso(plus(1))])
})
