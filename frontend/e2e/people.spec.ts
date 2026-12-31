import { expect, test } from '@playwright/test'

const person = (given: string, more: object) => ({
  id: `people/${given}`,
  name: `${given} Example`,
  given,
  family: 'Example',
  org: '',
  title: '',
  phones: '',
  emails: [],
  photo: null,
  sent: 0,
  received: 0,
  last_at: null,
  page_id: null,
  ...more,
})
const SAM = person('Sam', {
  title: 'Plumber',
  phones: '07700 900123',
  emails: ['sam@example.com', 'sam@work.example'],
  sent: 3,
  received: 4,
  last_at: new Date().toISOString(),
})
const PRIYA = person('Priya', { phones: '07700 900456' })

const email = (n: number) => ({
  id: n.toString(16).padStart(16, '0'),
  box: 'important',
  subject: `Email ${n}`,
  snippet: 'About the boiler',
  sender: 'Sam Example',
  address: 'sam@example.com',
  senders: ['Sam Example'],
  at: '2026-12-01T09:00:00Z',
  count: 1,
  unread: false,
  starred: false,
  answered: false,
  attachments: false,
  later: false,
})

test('a person opens on how to reach them, with all their email below', async ({ page }) => {
  await page.route('**/api/contacts?*', (r) => r.fulfill({ json: [PRIYA, SAM] }))
  await page.route('**/api/contacts', (r) => r.fulfill({ json: [PRIYA, SAM] }))
  await page.route('**/api/mail', async (r) => r.fulfill({ json: { ...(await (await r.fetch()).json()), granted: true, can_act: true } }))
  await page.route('**/api/mail/with?*', (r) => {
    const u = new URL(r.request().url())
    expect(u.searchParams.getAll('address')).toEqual(SAM.emails)
    const skip = Number(u.searchParams.get('skip'))
    return r.fulfill({
      json: { threads: Array.from({ length: 30 }, (_, i) => email(skip + i + 1)), next: skip ? null : 30 },
    })
  })
  await page.route('**/api/mail/threads/*', (r) =>
    r.fulfill({ json: { ...email(12), subject: 'Email 12', messages: [], labels: [], link: 'https://mail.google.com/' } }),
  )
  await page.goto('/contacts')
  await expect(page.getByRole('heading', { name: 'Contacts', exact: true })).toBeVisible()
  await page.getByRole('listitem').filter({ hasText: 'Emailed today' }).click()

  const sam = page.getByRole('dialog', { name: 'Sam Example' })
  const phone = sam.getByRole('link', { name: '07700 900123' })
  await expect(phone).toHaveAttribute('href', /^tel:/)
  await expect(sam.getByRole('button', { name: /Email \d/ })).toHaveCount(30)
  await expect(phone).toBeInViewport()
  const top = async (l: typeof phone) => (await l.boundingBox())!.y
  expect(await top(phone)).toBeLessThan(await top(sam.getByRole('button', { name: 'Email 1 1 Dec' })))
  await sam.getByRole('button', { name: 'Show more' }).click()
  await expect(sam.getByRole('button', { name: /Email \d/ })).toHaveCount(60)

  // An email opens over them; closing it comes back to the same place in the list.
  const twelfth = sam.getByRole('button', { name: 'Email 12 1 Dec' })
  await twelfth.click()
  await expect(page.getByRole('dialog', { name: 'Email 12' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog', { name: 'Email 12' })).toBeHidden()
  await expect(twelfth).toBeInViewport()
  await page.keyboard.press('Escape')
  await expect(sam).toBeHidden()

  // Someone with no address has only their number.
  await page.getByRole('link', { name: 'Priya Example' }).click()
  const priya = page.getByRole('dialog', { name: 'Priya Example' })
  await expect(priya.getByRole('link', { name: '07700 900456' })).toBeVisible()
  await expect(priya.getByText('Emails')).toHaveCount(0)
})

test('the + adds a person, who can be changed, deleted and brought back', async ({ page }) => {
  await page.setViewportSize({ width: 412, height: 915 })
  await page.goto('/contacts')
  await page.getByRole('button', { name: 'New contact' }).click()
  const form = page.getByRole('dialog', { name: 'New contact' })
  await form.getByLabel('Name').fill('Lena Ortiz')
  await form.getByLabel('Phone').fill('07700 900789')
  await form.getByRole('button', { name: 'Add' }).click()

  const lena = page.getByRole('dialog', { name: 'Lena Ortiz' })
  await expect(lena.getByRole('link', { name: '07700 900789' })).toBeVisible()
  await lena.getByRole('button', { name: 'Edit' }).click()
  await page.getByLabel('Email').fill('lena@example.net')
  await page.getByRole('button', { name: 'Save' }).click()
  await expect(lena.getByRole('link', { name: 'lena@example.net' })).toBeVisible()

  await lena.getByRole('button', { name: 'Edit' }).click()
  await page.getByRole('button', { name: 'Delete' }).click()
  const row = page.getByRole('main').getByRole('link', { name: 'Lena Ortiz' })
  await expect(row).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(row).toBeVisible()
  await row.click()
  await expect(lena.getByRole('link', { name: 'lena@example.net' })).toBeVisible()
})

test('saving people to Google is offered once, then the form says where they go', async ({ page }) => {
  const status = { google: true, can_connect: true, saves: false, account: 'me@example.com', only_here: 2, saved: 1, phones: [] }
  await page.route('**/api/contacts/status', (r) => r.fulfill({ json: { ...status, synced_at: '2026-12-01T09:00:00Z', error: null } }))
  await page.goto('/contacts')
  const offer = page.getByRole('region', { name: 'Save to Google Contacts' })
  await expect(offer).toContainText('includes the 2 you’ve already added')
  await page.getByRole('button', { name: 'New contact' }).click()
  await expect(page.getByText('Kept in Harbour only.')).toBeVisible()

  status.saves = true
  await page.reload()
  await page.getByRole('button', { name: 'New contact' }).click()
  await expect(page.getByText('Also saved to Google Contacts, in me@example.com.')).toBeVisible()
  await expect(offer).toHaveCount(0)

  status.saves = false
  await page.reload()
  await offer.getByRole('button', { name: 'Not now' }).click()
  await page.reload()
  await expect(page.getByRole('button', { name: 'New contact' })).toBeVisible()
  await expect(offer).toHaveCount(0)
})

test('a sentence says whose birthday is near, and nothing on other days', async ({ page }) => {
  await page.clock.setFixedTime(new Date('2026-12-10T10:00:00'))
  const kim = person('Kim', { birthday: '1990-12-25', emails: ['kim@example.com'] })
  await page.route('**/api/contacts', (r) => r.fulfill({ json: [kim, { ...SAM, last_at: '2026-12-09T09:00:00Z' }] }))
  await page.goto('/contacts')
  await expect(page.getByRole('link', { name: 'Kim Example' })).toBeVisible()
  await expect(page.getByText(/birthday|close by/)).toHaveCount(0)

  await page.clock.setFixedTime(new Date('2026-12-22T10:00:00'))
  await page.goto('/contacts')
  await expect(page.getByText('It’s Kim’s birthday on Friday.')).toBeVisible()
  await page.getByRole('button', { name: 'Kim’s' }).click()
  await expect(page.getByRole('dialog', { name: 'Kim Example' }).getByText('25 December')).toBeVisible()
})

test('who is waiting for a reply is checked first, then shows on Contacts', async ({ page }) => {
  const link = 'https://mail.google.com/mail/u/0/#all/00000000000000aa'
  const pick = { at: '2026-12-22T09:00:00Z', new: false, later: false, checked: false }
  let shown = false
  const picks = [
    { ...pick, id: '00000000000000aa', link, sender: 'Sam Example', subject: 'Friday', said: 'yes', about: 'Asks if Friday suits you', waiting: true },
    { ...pick, id: '00000000000000bb', link, sender: 'Kim Example', subject: 'The shed', said: 'no', about: 'Wants to hear about the shed', waiting: false, new: true },
  ]
  await page.route('**/api/contacts', (r) => r.fulfill({ json: [{ ...SAM, last_at: '2026-12-22T09:00:00Z' }] }))
  await page.route('**/api/mail', (r) => r.fulfill({ json: { granted: true, can_act: true } }))
  await page.route('**/api/mail/waiting/picks', (r) =>
    r.fulfill({ json: { shown, ai: 'Claude', reading: 0, private: 1, picks } }),
  )
  await page.route('**/api/mail/waiting/shown', (r) => {
    shown = r.request().postDataJSON().shown
    return r.fulfill({ status: 204 })
  })
  await page.route('**/api/mail/waiting', (r) =>
    r.fulfill({ json: { people: shown ? picks.filter((p) => p.waiting).map((p) => ({ address: `${p.sender.split(' ')[0].toLowerCase()}@example.com`, name: p.sender, link })) : [] } }),
  )
  await page.route('**/api/mail/threads/*/waiting', (r) => {
    const p = picks.find((x) => r.request().url().includes(x.id))!
    const said = r.request().postDataJSON()
    Object.assign(p, { waiting: said.waiting, checked: said.checked })
    return r.fulfill({ status: 204 })
  })
  await page.route('**/api/mail/threads/00000000000000aa', (r) =>
    r.fulfill({
      json: {
        id: '00000000000000aa', subject: 'Friday', link, can_act: true, account_id: 'main', in_inbox: true, waiting: picks[0].waiting,
        starred: false, trashed: false, spam: false, later: false, until: null, nudge: null, labels: [],
        messages: [{ id: 'm1', from: 'Sam Example', address: 'sam@example.com', to: 'me', at: pick.at, text: 'Does Friday suit you?', files: [], mine: false, unread: false, answer: { to: [], others: [] } }],
      },
    }),
  )

  await page.goto('/contacts')
  await expect(page.getByRole('link', { name: 'Sam Example' }).first()).toBeVisible()
  await expect(page.getByText('waiting for a reply')).toHaveCount(0)

  // The AI missed one: putting it right moves it up.
  await page.goto('/email/waiting')
  await expect(page.getByText('1 email kept from it, as private.')).toBeVisible()
  await page.getByRole('button', { name: 'Needs a reply' }).click()
  await expect(page.getByText('Checked')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Needs a reply' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Show on Contacts' }).click()
  await expect(page.getByRole('button', { name: 'Stop showing on Contacts' })).toBeVisible()

  await page.goto('/contacts')
  await expect(page.getByText('Sam and Kim Example are waiting for a reply.')).toBeVisible()
  await page.getByRole('button', { name: 'Sam', exact: true }).click()
  await page.getByRole('button', { name: 'Dismiss' }).click()
  await expect(page.getByRole('button', { name: 'Dismiss' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Close' }).click()
  await expect(page.getByText('Kim Example is waiting for a reply.')).toBeVisible()
})
