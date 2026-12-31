import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { createNote } from './helpers'

// Emails and meetings made into tasks and events. Google and the AI are pretended; tasks are real.

test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

const LINK = 'https://mail.google.com/mail/u/0/#all/18c1f0a2b3c4d5e6'
const task = (text: string, more: object = {}) => ({
  type: 'task',
  text,
  due: null,
  time: null,
  repeat: null,
  list: null,
  priority: 0,
  ...more,
})

async function pretendEmail(page: Page, request: APIRequestContext) {
  await page.route('**/api/mail', (route) => route.fulfill({ json: { granted: true, can_act: true } }))
  await page.route('**/api/mail/threads/18c1f0a2b3c4d5e6', (route) =>
    route.fulfill({
      json: {
        id: '18c1f0a2b3c4d5e6',
        subject: 'Viewing the flat',
        link: LINK,
        can_act: true,
        account_id: 'main',
        labels: [],
        in_inbox: true,
        starred: false,
        trashed: false,
        spam: false,
        later: false,
        messages: [
          {
            id: 'm1',
            from: 'Sam Reed',
            address: 'sam@example.com',
            to: 'Me',
            at: '2026-12-24T09:00:00Z',
            text: 'Hello,\n\nThe flat on Quay Street is free to see on Saturday 6 February 2027 at 11am. It’s number 4, by the bridge.\n\nCould you send me the signed form by the Thursday before, and bring some ID on the day?\n\nThanks,\nSam',
            files: [],
            mine: false,
            unread: false,
            answer: { to: [], others: [] },
          },
        ],
      },
    }),
  )
  await page.route('**/api/mail/threads/18c1f0a2b3c4d5e6/event', (route) =>
    route.fulfill({
      json: {
        event: { title: 'Flat viewing', day: '2027-02-06', at: '11:00', minutes: 30, last: null, location: '4 Quay Street' },
        private: false,
      },
    }),
  )
  // What the server does with what the AI reads, as this one has no Gmail to read.
  await page.route('**/api/mail/threads/18c1f0a2b3c4d5e6/task', async (route) => {
    await new Promise((done) => setTimeout(done, 600))
    const add = async (data: object) => (await request.post('/api/tasks', { data })).json()
    const main = await add({ text: 'Get ready for the flat viewing', due: '2027-02-04', link: LINK, link_title: 'Viewing the flat' })
    await add({ text: 'Send Sam the signed form', due: '2027-02-04', parent_id: main.id })
    await add({ text: 'Bring ID to the flat viewing', due: '2027-02-06', parent_id: main.id })
    await route.fulfill({ status: 201, json: { task: main, under: 2, private: false } })
  })
}

/** Keeps the events added. */
async function pretendCalendar(page: Page) {
  const added: { title: string; day: string; at: string; source: object }[] = []
  await page.route('**/api/calendar/events', async (route) => {
    added.push(route.request().postDataJSON())
    await route.fulfill({ status: 201, json: { id: 'new', title: 'x', start: '2027-02-06', end: '2027-02-07', all_day: true } })
  })
  return added
}

const shot = async (page: Page, name: string) => {
  if (!process.env.SHOTS) return
  await page.waitForTimeout(500)
  await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` })
}

test('an email becomes a task with subtasks, and an event, each linked back to it', async ({ page, request }) => {
  await pretendEmail(page, request)
  const added = await pretendCalendar(page)
  await page.goto('/tasks?mail=18c1f0a2b3c4d5e6')
  const email = page.getByRole('dialog', { name: 'Viewing the flat' })
  const more = async (action: string) => {
    await email.getByRole('button', { name: 'More' }).tap()
    await page.getByRole('menuitem', { name: action }).tap()
  }
  await expect(email.getByRole('button', { name: 'Reply later' })).toBeVisible()
  await shot(page, 'email')
  await more('Create task')
  await expect(page.getByText('Reading the email…')).toBeVisible()
  await expect(page.getByText('Task created: Get ready for the flat viewing')).toBeVisible()
  await expect(page.getByText('With 2 subtasks')).toBeVisible()
  // The email says so, so it isn't made twice.
  const made = email.getByRole('link', { name: 'Get ready for the flat viewing' })
  await expect(made).toBeVisible()
  await shot(page, 'email-made')
  await page.getByRole('button', { name: 'Undo' }).tap()
  await expect(made).toHaveCount(0)
  expect(await (await request.get('/api/tasks')).json()).not.toContainEqual(expect.objectContaining({ text: 'Send Sam the signed form' }))
  await more('Create task')
  await expect(made).toBeVisible()

  await more('Add event')
  const form = page.getByRole('dialog', { name: 'New event' })
  await expect(form.getByLabel('Event', { exact: true })).toHaveValue('Flat viewing')
  await shot(page, 'email-event')
  await form.getByRole('button', { name: 'Add event' }).tap()
  await expect(form).toHaveCount(0)
  expect(added).toMatchObject([
    {
      title: 'Flat viewing',
      day: '2027-02-06',
      at: '11:00',
      minutes: 30,
      location: '4 Quay Street',
      source: { title: 'Viewing the flat', link: LINK },
    },
  ])

  await page.keyboard.press('Escape')
  await expect(email).toHaveCount(0)
  await expect(page.getByRole('main').getByText('Get ready for the flat viewing')).toBeVisible()
  await expect(page.getByRole('main').getByText('Send Sam the signed form')).toBeVisible()
  await shot(page, 'task')
  await page.getByRole('button', { name: 'Viewing the flat' }).tap()
  await expect(page.getByRole('dialog', { name: 'Viewing the flat' })).toBeVisible()
})

test('a meeting’s action items become tasks or an event, once', async ({ page, request }) => {
  const added = await pretendCalendar(page)
  const id = await createNote(request, 'Kitchen plans', 'We agreed on the green tiles.')
  // A meeting's note, as this server can't write one up.
  await page.route(`**/api/items/${id}`, async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), source: 'meeting' } })
  })
  let actions = [
    { ...task('Order the tiles', { due: '2027-02-05' }), key: 'a', keep: true },
    { ...task('Meet the builder at the house', { due: '2027-02-08', time: '09:30' }), key: 'b', keep: true },
    { ...task('Sam: Ring the plumber'), key: 'c', keep: false },
  ]
  await page.route(`**/api/meetings/${id}/to-do`, (route) => route.fulfill({ json: { actions } }))
  await page.route(`**/api/meetings/${id}/to-do/dealt-with`, async (route) => {
    const { keys } = route.request().postDataJSON()
    actions = actions.filter((a) => !keys.includes(a.key))
    await route.fulfill({ status: 204 })
  })
  await page.goto(`/?item=${id}`)
  await shot(page, 'meeting')
  await page.getByRole('button', { name: 'Add 3 action items to your tasks' }).tap()
  const sheet = page.getByRole('dialog', { name: 'From this meeting' })
  await expect(sheet.getByRole('button', { name: 'Add 2 tasks' })).toBeVisible()
  await shot(page, 'meeting-tasks')

  await sheet.getByRole('button', { name: 'Make it an event' }).nth(1).tap()
  const form = page.getByRole('dialog', { name: 'New event' })
  await expect(form.getByLabel('Starts')).toHaveValue('09:30')
  await form.getByRole('button', { name: 'Add event' }).tap()
  await expect(form).toHaveCount(0)
  expect(added).toMatchObject([
    { title: 'Meet the builder at the house', day: '2027-02-08', at: '09:30', source: { title: 'Kitchen plans', link: `/?item=${id}` } },
  ])
  await expect(sheet.getByLabel('Edit')).toHaveCount(2)
  await sheet.getByRole('button', { name: 'Add 1 task' }).tap()
  await expect(page.getByRole('button', { name: /action item/ })).toHaveCount(0)

  await page.getByRole('main').getByRole('button', { name: 'Back' }).tap()
  await page.getByRole('button', { name: 'Open menu' }).tap()
  await page.getByRole('complementary').getByRole('button', { name: /^Daily/ }).tap()
  await page.getByRole('complementary').getByRole('button', { name: /^Tasks/ }).tap()
  await expect(page.getByText('Order the tiles')).toBeVisible()
  await page.getByRole('button', { name: 'Kitchen plans' }).tap()
  await expect(page).toHaveURL(new RegExp(id))
})
