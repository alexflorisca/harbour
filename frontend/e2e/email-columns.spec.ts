import { expect, test, type Page } from '@playwright/test'

// Emails laid out in columns, on a phone. The emails are pretended.

async function open(page: Page, html: string) {
  await page.route('**/api/mail', (r) => r.fulfill({ json: { granted: true, can_act: true } }))
  await page.route('**/api/mail/threads/t1*', (r) =>
    r.fulfill({
      json: {
        id: 't1', subject: 'Your receipt', link: 'https://mail.google.com/', can_act: false, account_id: 'main', labels: [],
        in_inbox: true, starred: false, trashed: false, spam: false, later: false,
        messages: [{
          id: 'm1', from: 'Northwind Hosting', address: 'billing@example.com', to: 'me', at: '2026-12-24T09:00:00Z',
          text: '', html, designed: true, files: [], mine: false, unread: false, answer: { to: [], others: [] },
        }],
      },
    }),
  )
  await page.goto('/tasks?mail=t1')
  const body = page.frameLocator('iframe[title="Message"]').locator('body')
  await expect(body).toBeVisible()
  return body
}

/** How many lines each word of some text is spread over. */
const linesPerWord = (el: HTMLElement) =>
  [...el.textContent!.matchAll(/\S+/g)].map((word) => {
    const range = el.ownerDocument.createRange()
    range.setStart(el.firstChild!, word.index)
    range.setEnd(el.firstChild!, word.index + word[0].length)
    return new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size
  })

const overflow = (el: HTMLElement) => el.ownerDocument.documentElement.scrollWidth - el.ownerDocument.documentElement.clientWidth

const item = (name: string, amount: string, each: string) => `
  <table cellpadding="0" cellspacing="0" style="width:100%"><tr>
    <td style="min-width:32px;width:32px"></td>
    <td><span class="name" style="font-size:14px;word-break:break-word">${name}</span><br><span style="font-size:12px">Qty 103,504</span></td>
    <td style="min-width:16px;width:16px"></td>
    <td align="right" style="vertical-align:top"><table style="width:100%">
      <tr><td align="right" nowrap><span style="font-size:14px;white-space:nowrap">${amount}</span></td></tr>
      <tr><td align="right" nowrap><span class="each" style="font-size:12px">${each}</span></td></tr></table></td>
    <td style="min-width:32px;width:32px"></td>
  </tr></table>`

// At 360 the price alone takes most of the row, so the item only gets room for its longest word.
for (const [width, size, room] of [[360, 'default', 50], [412, 'default', 70], [412, 'large', 70]] as const)
  test(`a receipt's items keep their words whole beside a long price, ${width}px wide, ${size} text`, async ({ page }) => {
    await page.setViewportSize({ width, height: 800 })
    await page.addInitScript((s) => localStorage.setItem('text-size', s), size)
    const body = await open(page, item('Storage (per GB / min)', '$0.36', '$0.00000312345678 each') + item('Support', '$5.00', '$5.00 each'))
    const name = body.locator('.name').first()
    await expect.poll(async () => Math.max(...(await name.evaluate(linesPerWord)))).toBe(1)
    // The long price gives way, so the item isn't left with a word to a line. A short one stays in one piece.
    await expect.poll(() => body.locator('.each').first().evaluate(linesPerWord)).toEqual([1, 1])
    expect(await name.evaluate((el) => el.closest('td')!.offsetWidth)).toBeGreaterThan(room)
    expect(await body.locator('.each').last().evaluate((el) => el.getClientRects().length)).toBe(1)
    expect(await body.evaluate(overflow)).toBeLessThanOrEqual(0)
    if (process.env.SHOTS) await page.waitForTimeout(600)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/columns-${width}-${size}.png` })
  })

test('a long web address in a column breaks instead of shrinking the email', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  const body = await open(page, `<table><tr><td class="name">Reference</td><td>https://example.com/${'a1B2c3'.repeat(20)}</td></tr></table>`)
  await expect.poll(() => body.locator('.name').evaluate(linesPerWord)).toEqual([1])
  expect(await body.evaluate((el) => el.style.zoom)).toBe('')
  expect(await body.evaluate(overflow)).toBeLessThanOrEqual(0)
})
