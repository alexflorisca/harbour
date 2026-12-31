import { expect, test } from '@playwright/test'

// Emails and events read before they're opened. Google is pretended.

test('an email opens from the device, without waiting for Gmail', async ({ page }) => {
  const id = '18c1f0a2b3c4d5e6'
  const at = new Date().toISOString()
  const row = {
    id, at, subject: 'Mooring fees', sender: 'Robin', address: 'robin@example.com', box: 'important', snippet: 'Two are free',
    senders: ['Robin'], count: 1, unread: false, starred: false, later: false, answered: false, attachments: false,
    unsubscribe: null, unsubscribed: false, dealt_with: false, account_id: 'main', link: `https://mail.google.com/mail/u/0/#all/${id}`,
  }
  await page.route('**/api/mail', (r) =>
    r.fulfill({ json: { granted: true, can_act: true, refreshed_at: at, later: [], important: [row], new: [], feed: [], promo: [], paper: [] } }),
  )
  const asked: string[] = []
  await page.route(`**/api/mail/threads/${id}*`, async (r) => {
    asked.push(new URL(r.request().url()).search)
    // Opened, Gmail never answers.
    if (asked.at(-1) !== '?ahead=true') return
    await r.fulfill({
      json: {
        id, subject: row.subject, account_id: 'main', link: row.link, can_act: true, in_inbox: true, starred: false, trashed: false,
        spam: false, later: false, until: null, nudge: null, waiting: false, labels: [],
        messages: [{ id: 'm1', from: 'Robin', address: 'robin@example.com', to: 'you', at, text: 'There are still two moorings free.',
          html: '', designed: false, calendar: null, mine: false, unread: false, files: [], answer: { to: [], others: [] } }],
      },
    })
  })
  await page.goto('/email')
  await expect.poll(() => asked).toEqual(['?ahead=true'])
  await page.getByText('Mooring fees').click()
  await expect(page.getByRole('dialog', { name: 'Mooring fees' }).getByText('There are still two moorings free.')).toBeVisible()

  // And after the app has been closed, when it is also checked with Gmail.
  await page.waitForTimeout(5000)
  await page.goto(`/email?open=${id}`)
  await expect(page.getByRole('dialog', { name: 'Mooring fees' }).getByText('There are still two moorings free.')).toBeVisible()
  await expect.poll(() => asked.at(-1)).toBe('')
})
