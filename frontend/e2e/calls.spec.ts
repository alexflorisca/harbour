import { expect, test, type Page } from '@playwright/test'
import { createNote } from './helpers'

// Numbers kept for made-up examples. The browser speaks American English, as many do, but is in London.
test.use({ viewport: { width: 412, height: 780 }, hasTouch: true, isMobile: true, timezoneId: 'Europe/London', locale: 'en-US' })

/** The calls the page asks the phone to make. */
async function calls(page: Page) {
  const made: string[] = []
  const browser = await page.context().newCDPSession(page)
  await browser.send('Page.enable')
  browser.on('Page.frameRequestedNavigation', ({ url }) => void (url.startsWith('tel:') && made.push(url)))
  return made
}

test('a number in a note calls when it’s tapped, without starting to edit', async ({ page, request }) => {
  const id = await createNote(request, 'Boiler repair', 'Coming on 24/12/2026.</p><p>Office: 020 7946 0123</p><p>Order 12345 67890')
  const made = await calls(page)
  await page.goto(`/?item=${id}`)
  await expect(page.locator('.phone-number')).toHaveCount(1)
  await page.locator('.phone-number').tap()
  await expect.poll(() => made).toEqual(['tel:+442079460123'])
  await expect(page.locator('.ProseMirror')).not.toBeFocused()
})

test('a number in an answer calls when it’s tapped', async ({ page }) => {
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), ask: 'claude' } })
  })
  const events = [
    ['sources', []],
    ['text', 'Ring **Sam Reed** on 020 7946 0123.\n\n- Mobile: **07400 123456**'],
    ['done', { cited: [] }],
  ]
  await page.route('**/api/ask', (route) =>
    route.fulfill({
      contentType: 'text/event-stream',
      body: events.map(([type, data]) => `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`).join(''),
    }),
  )
  const made = await calls(page)
  await page.goto('/ask')
  await page.getByPlaceholder('Ask a question…').fill('How do I reach Sam?')
  await page.getByRole('button', { name: 'Ask', exact: true }).last().tap()
  await expect(page.getByRole('link', { name: '07400 123456' })).toHaveAttribute('href', 'tel:+447400123456')
  await page.getByRole('link', { name: '020 7946 0123' }).tap()
  await expect.poll(() => made).toEqual(['tel:+442079460123'])
})

test('a number in an email calls when it’s tapped', async ({ page }) => {
  const message = (id: string, more: object) => ({
    id,
    sender: 'Sam Reed',
    address: 'sam@example.com',
    to: 'Me <me@example.com>',
    cc: '',
    at: '2026-12-24T09:00:00Z',
    text: '',
    files: [],
    ...more,
  })
  await page.route('**/api/mail', (route) => route.fulfill({ json: { granted: true, can_act: true } }))
  await page.route('**/api/mail/threads/t1*', (route) =>
    route.fulfill({
      json: {
        id: 't1',
        subject: 'Boiler',
        link: 'https://mail.google.com/',
        can_act: false,
        account_id: 'main',
        labels: [],
        in_inbox: true,
        starred: false,
        trashed: false,
        spam: false,
        later: false,
        messages: [
          message('m1', {
            html: '<table bgcolor="#224466"><tr><td style="color:#fff">Call <b>020 7946 0123</b></td></tr></table>',
            designed: true,
          }),
        ],
      },
    }),
  )
  const made = await calls(page)
  await page.goto('/tasks?mail=t1')
  await page.frameLocator('iframe[title="Message"]').getByRole('link', { name: '020 7946 0123' }).tap()
  await expect.poll(() => made).toEqual(['tel:+442079460123'])
})
