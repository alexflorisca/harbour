import { expect, test, type Page } from '@playwright/test'

// An event's emails are cards that open the email itself, as the Email section shows it. The emails are pretended.

const soon = new Date()
soon.setDate(soon.getDate() + 9)
soon.setHours(15, 0, 0, 0)
const thread = '18c1f0a2b3c4d5e6'
const card = (title: string, id: string) => ({
  title, from: 'Northwind Clinic', at: '2026-12-01T09:00:00Z', link: `https://mail.google.com/mail/#all/${id}`,
})
const booking = {
  id: 'reminder:r1', reminder_id: 'r1', item_id: 'a'.repeat(32), title: 'Appointment with Northwind Clinic', all_day: false,
  start: soon.toISOString(), end: new Date(+soon + 3600_000).toISOString(), location: null, link: null,
}

async function pretendMail(page: Page) {
  await page.route('**/api/mail', async (r) => r.fulfill({ json: { ...(await (await r.fetch()).json()), granted: true, can_act: true } }))
  await page.route(`**/api/mail/threads/${thread}`, (r) =>
    r.fulfill({
      json: {
        id: thread, subject: 'Appointment confirmation', can_act: true, in_inbox: true, trashed: false, spam: false, labels: [], link: '',
        messages: [
          {
            id: 'm1', from: 'Northwind Clinic', address: 'hello@northwind.example', to: 'me', at: '2026-12-01T09:00:00Z',
            text: 'Please arrive ten minutes early.', files: [], mine: false, unread: false, answer: { to: [], others: [] },
          },
        ],
      },
    }),
  )
}

for (const width of [360, 1280])
  test(`a booking opens as an event with its emails as cards, ${width}px wide`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 })
    await pretendMail(page)
    await page.route('**/api/calendar/event?*', (r) =>
      r.fulfill({
        json: {
          ...booking, people: [], invited_by: null, my_answer: null, notes: [], files: [], calendar: null, note: null, source: null,
          related: {
            named: [], tasks: [], notes: [], mail: null,
            emails: [card('Appointment confirmation', thread), card(`See you soon ${'at the clinic '.repeat(9)}`, '18c1f0a2b3c4d5e7')],
          },
        },
      }),
    )
    await page.goto('/calendar?event=reminder%3Ar1')
    const event = page.getByRole('dialog', { name: booking.title })
    const cards = event.getByRole('listitem').getByRole('link')
    await expect(cards).toHaveCount(2)
    for (const c of await cards.all()) {
      await expect.poll(async () => (await c.boundingBox())!.height).toBeLessThan(56)
      const box = (await c.boundingBox())!
      expect(box.x + box.width).toBeLessThanOrEqual(width)
    }
    await expect(page.getByText('Please arrive')).toBeHidden()
    await page.waitForTimeout(500)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/booking-${width}.png` })

    await cards.first().click()
    const email = page.getByRole('dialog', { name: 'Appointment confirmation' })
    await expect(email.getByText('Please arrive ten minutes early.')).toBeVisible()
    await page.waitForTimeout(500)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/booking-email-${width}.png` })
    await page.keyboard.press('Escape')
    await expect(email).toBeHidden()
    await expect(event).toBeVisible()
  })

test('a related email opens as it does in the Email section', async ({ page, request }) => {
  await pretendMail(page)
  const note = await (await request.post('/api/items', { data: { kind: 'note', title: 'Clinic questions' } })).json()
  const email = { ...note, id: 'b'.repeat(32), kind: 'document', source: 'gmail', title: 'Appointment confirmation', email: card('', thread) }
  await page.route(`**/api/items/${note.id}/written-before`, (r) => r.fulfill({ json: [email] }))
  await page.goto(`/?item=${note.id}`)
  await page.getByRole('button', { name: 'Appointment confirmation' }).click()
  await expect(page.getByRole('dialog', { name: 'Appointment confirmation' }).getByText('Please arrive ten minutes early.')).toBeVisible()
  await expect(page).toHaveURL(new RegExp(`item=${note.id}`))
})
