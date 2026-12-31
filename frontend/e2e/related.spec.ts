import { expect, test } from '@playwright/test'
import { createNote } from './helpers'

// Numbers are read as ones from here.
test.use({ timezoneId: 'Europe/London', locale: 'en-GB' })

const soon = (days: number, hour: number) => {
  const d = new Date()
  d.setDate(d.getDate() + days)
  d.setHours(hour, 0, 0, 0)
  return d.toISOString()
}

test('an event leads to its people and what goes with them, and back', async ({ page, request }) => {
  const ids: string[] = []
  for (const n of [1, 2, 3, 4]) ids.push(await createNote(request, `Quote ${n}`, 'For the kitchen'))
  const notes = (await (await request.get('/api/items')).json()).items.filter((i: { id: string }) => ids.includes(i.id))
  const task = await (await request.post('/api/tasks', { data: { text: 'Send Sam the plans' } })).json()
  const sam = {
    id: 'people/1', name: 'Sam Example', given: 'Sam', family: 'Example', emails: ['sam@example.com'], phones: '07700 900123',
    photo: null, sent: 3, received: 2, last_at: null, page_id: 'abc',
  }
  const lunch = {
    id: 'lunch', account_id: '', title: 'Lunch with Sam', all_day: false, start: soon(1, 12), end: soon(1, 13), location: null,
    link: null, editable: true, repeats: false, guests: 2,
  }
  const mail = {
    id: '00000000000000aa', box: 'important', subject: 'The kitchen', snippet: 'Here is the quote', sender: 'Sam Example',
    address: 'sam@example.com', senders: ['Sam Example'], at: '2026-12-01T09:00:00Z', count: 1, unread: false, starred: false,
    answered: false, attachments: false, later: false,
  }
  await page.route('**/api/calendar/event?*', (r) =>
    r.fulfill({
      json: {
        ...lunch, people: [{ name: 'Sam', email: 'sam@example.com', answer: 'yes' }, { name: 'Kim', email: 'kim@example.com', answer: null }],
        invited_by: null, my_answer: null, notes: [], files: [], calendar: null, note: null,
        related: { named: [], tasks: [task], notes: notes.slice(0, 3), mail: { addresses: ['sam@example.com', 'kim@example.com'], between: 1 } },
      },
    }),
  )
  await page.route('**/api/contacts/person?*', (r) => r.fulfill({ json: sam }))
  await page.route('**/api/contacts/related?*', (r) =>
    r.fulfill({ json: { events: [lunch], tasks: [task], notes: notes.slice(0, 3), more_notes: true } }),
  )
  await page.route('**/api/mail', async (r) => r.fulfill({ json: { ...(await (await r.fetch()).json()), granted: true, can_act: true } }))
  await page.route('**/api/mail/with?*', (r) => {
    const q = new URL(r.request().url()).searchParams
    // An event shows a few; a person, all of them.
    if (q.getAll('address').length > 1) expect(q.get('limit')).toBe('3')
    else expect(q.has('limit')).toBe(false)
    return r.fulfill({ json: { threads: [mail], next: null } })
  })

  await page.goto('/calendar?event=lunch')
  const event = page.getByRole('dialog', { name: 'Lunch with Sam' })
  await expect(event.getByRole('link', { name: /Send Sam the plans/ })).toBeVisible()
  await expect(event.getByRole('link', { name: /Quote/ })).toHaveCount(3)
  await expect(event.getByRole('button', { name: /The kitchen/ })).toBeVisible()
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/event.png` })

  await event.getByRole('button', { name: 'Sam', exact: true }).click()
  const person = page.getByRole('dialog', { name: 'Sam Example' })
  await expect(person.getByRole('link', { name: /Lunch with Sam.*Tomorrow, 12:00/ })).toBeVisible()
  await expect(person.getByRole('link', { name: 'See all' })).toHaveAttribute('href', '/about/abc')
  await expect(person.getByRole('button', { name: /The kitchen/ })).toBeVisible()
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/person.png` })

  // Escape closes only what's on top.
  await page.keyboard.press('Escape')
  await expect(person).toBeHidden()
  await expect(event).toBeVisible()

  await event.getByRole('button', { name: 'Sam', exact: true }).click()
  await person.getByRole('link', { name: /Quote/ }).first().click()
  await expect(page.locator('.ProseMirror')).toContainText('For the kitchen')
  await page.goBack()
  await expect(person).toBeVisible()
})

test('an event that names an organisation has its number, emails and files', async ({ page }) => {
  const visit = {
    id: 'visit', account_id: '', title: 'Northwind boiler service', all_day: false, start: soon(2, 9), end: soon(2, 10), location: null,
    link: null, editable: true, repeats: false, guests: 0,
  }
  const email = {
    title: 'Your engineer visit', from: 'Northwind', at: '2026-12-01T09:00:00Z', link: 'https://mail.google.com/mail/#all/18c1f0a2b3c4d5e6',
  }
  await page.route('**/api/calendar/event?*', (r) =>
    r.fulfill({
      json: {
        ...visit, people: [], invited_by: null, my_answer: null, notes: [], files: [], calendar: null, note: null,
        related: {
          named: [], tasks: [], notes: [], mail: null, organisations: [{ name: 'Northwind', phone: '0808 157 0123', email }],
          emails: [email], files: [{ ...email, title: 'Service plan.pdf' }],
        },
      },
    }),
  )
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/calendar?event=visit')
  const event = page.getByRole('dialog', { name: 'Northwind boiler service' })
  await expect(event.getByRole('link', { name: '0808 157 0123' })).toHaveAttribute('href', 'tel:+448081570123')
  await expect(event.getByRole('link', { name: /Your engineer visit/ })).toBeVisible()
  await expect(event.getByRole('link', { name: /Service plan/ })).toBeVisible()
  await page.waitForTimeout(500)
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/event-org.png` })
})

test('a receipt shows its payment, which opens in Money', async ({ page, request }) => {
  const receipt = await (await request.post('/api/receipts')).json()
  await request.put(`/api/items/${receipt.id}/receipt`, { data: { shop: 'Harbour Kettles', date: '2026-12-01', total: '£43.94' } })
  await page.route('**/receipt/with', (r) =>
    r.fulfill({ json: [{ text: 'Paid from Everyday', day: '2026-12-04', link: '/money?tab=transactions&payment=t1' }] }),
  )
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(`/?item=${receipt.id}`)
  const paid = page.getByRole('link', { name: /Paid from Everyday/ })
  await expect(paid).toContainText('4 Dec 2026')
  await page.waitForTimeout(400)
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/receipt.png` })
  await paid.click()
  await expect(page).toHaveURL(/payment=t1/)
})
