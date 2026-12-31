import { expect, test } from '@playwright/test'

// An open email's actions. Gmail is pretended.

const id = '18c1f0a2b3c4d5e6'
const list = {
  id,
  subject: 'Spring news from the boatyard',
  sender: 'The Boatyard',
  address: 'news@example.com',
  at: new Date().toISOString(),
  starred: false,
  later: false,
  account_id: 'main',
  link: `https://mail.google.com/mail/u/0/#all/${id}`,
}
const text = 'Hello,\n\nThe slipway opens again on Monday, and there are still two moorings free.\n\nHave you thought about yours?\n\nRobin'

for (const [name, viewport, size] of [
  ['phone', { width: 412, height: 915 }, 'default'],
  ['phone with large text', { width: 360, height: 740 }, 'large'],
  ['desktop', { width: 1280, height: 800 }, 'default'],
] as const)
  test(`an open email keeps its actions to one row, on ${name}`, async ({ page }) => {
    await page.setViewportSize(viewport)
    await page.addInitScript((s) => localStorage.setItem('text-size', s), size)
    let box = 'feed'
    let waiting = true
    await page.route('**/api/mail', (r) =>
      r.fulfill({
        json: {
          granted: true,
          can_act: true,
          refreshed_at: list.at,
          later: [],
          important: [],
          new: [],
          feed: [],
          paper: [],
          [box]: [
            {
              ...list,
              box,
              snippet: 'The slipway opens again on Monday',
              senders: ['The Boatyard'],
              count: 1,
              unread: false,
              answered: false,
              attachments: false,
              unsubscribe: 'https://example.com/leave',
              unsubscribed: false,
              dealt_with: false,
            },
          ],
        },
      }),
    )
    await page.route(`**/api/mail/threads/${id}`, (r) =>
      r.fulfill({
        json: {
          ...list,
          mailing: { sender: list.sender, address: list.address, list: list.address, left: false },
          can_act: true,
          in_inbox: true,
          waiting,
          trashed: false,
          spam: false,
          labels: [],
          messages: [
            {
              id: 'm1',
              from: 'The Boatyard',
              address: list.address,
              to: 'me',
              at: list.at,
              text,
              files: [],
              mine: false,
              unread: false,
              answer: { to: [], others: [] },
            },
          ],
        },
      }),
    )
    await page.route(`**/api/mail/threads/${id}/waiting`, (r) => {
      waiting = false
      return r.fulfill({ status: 204 })
    })
    await page.route('**/api/mail/senders', (r) => {
      box = r.request().postDataJSON().box
      return r.fulfill({ status: 204 })
    })
    await page.goto('/email')
    await page.getByRole('button', { name: /^Newsletters/ }).click()
    await page.getByText(list.subject).first().click()
    const email = page.getByRole('dialog', { name: list.subject })

    // Asked again until the sheet has finished sliding up.
    const spread = async () => {
      const tops = await Promise.all(
        ['Reply', 'Reply later', 'Archive', 'More'].map(
          async (n) => (await email.getByRole('button', { name: n, exact: true }).boundingBox())!.y,
        ),
      )
      return Math.max(...tops) - Math.min(...tops)
    }
    await expect.poll(spread).toBeLessThan(1)
    await expect(email.getByRole('button', { name: 'Unsubscribe' })).toBeVisible()
    if (process.env.SHOTS) await page.waitForTimeout(600)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` })

    // The whole menu is on the screen, however short the email.
    await email.getByRole('button', { name: 'More' }).click()
    await expect(page.getByRole('menuitem', { name: 'Create task' })).toBeInViewport({ ratio: 1 })
    await expect(page.getByRole('menuitem', { name: 'Open in Gmail' })).toBeInViewport({ ratio: 1 })
    if (process.env.SHOTS) await page.waitForTimeout(400)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}-more.png` })
    // Esc closes the menu, not the email.
    await page.keyboard.press('Escape')
    await expect(page.getByRole('menu')).toHaveCount(0)
    await expect(email).toBeVisible()

    await email.getByRole('button', { name: 'Dismiss' }).click()
    await expect(email.getByText('Needs a reply')).toHaveCount(0)

    await email.getByRole('button', { name: 'Goes to Newsletters' }).click()
    if (process.env.SHOTS) await page.waitForTimeout(400)
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/${name}-place.png` })
    await page.getByRole('menuitemradio', { name: 'Receipts and notices' }).click()
    await expect(page.getByText('Mail from The Boatyard goes to Receipts and notices from now on')).toBeVisible()
    expect(box).toBe('paper')

    await email.getByRole('button', { name: 'More' }).click()
    await page.getByRole('menuitem', { name: 'Forward' }).click()
    await expect(email.getByRole('button', { name: 'Archive' })).toHaveCount(0)
  })

for (const [name, viewport, touch] of [
  ['phone', { width: 412, height: 915 }, true],
  ['desktop', { width: 1280, height: 800 }, false],
] as const)
  test.describe(`a promotion on ${name}`, () => {
    test.use({ viewport, hasTouch: touch })
    test('can be unsubscribed from in the list and at the top of the open email', async ({ page }) => {
      let asked = 0
      const box = 'promo'
      await page.route('**/api/mail', (r) =>
        r.fulfill({
          json: {
            granted: true,
            can_act: true,
            refreshed_at: list.at,
            [box]: [
              {
                ...list,
                box,
                snippet: '',
                senders: [list.sender],
                count: 1,
                unread: true,
                answered: false,
                attachments: false,
                unsubscribe: 'https://example.com/leave',
                unsubscribed: false,
                dealt_with: false,
                offer: 'Half price rope',
              },
            ],
          },
        }),
      )
      await page.route(`**/api/mail/threads/${id}`, (r) =>
        r.fulfill({
          json: {
            ...list,
            can_act: true,
            in_inbox: true,
            trashed: false,
            spam: false,
            labels: [],
            mailing: { sender: list.sender, address: list.address, list: list.address, left: false },
            messages: [
              {
                id: 'm1',
                from: list.sender,
                address: list.address,
                to: 'me',
                at: list.at,
                text: 'Half price rope.\n\n'.repeat(80),
                files: [],
                mine: false,
                unread: false,
                answer: { to: [], others: [] },
              },
            ],
          },
        }),
      )
      await page.route(`**/api/mail/threads/${id}/unsubscribe`, (r) => {
        asked++
        return r.fulfill({ json: { status: 'done', sender: list.sender, archived: 1, page: null } })
      })
      // Where a person presses: the middle of the words, whatever is over them by then.
      const press = async (button: ReturnType<typeof page.getByRole>) => {
        const at = (await button.boundingBox())!
        const [x, y] = [at.x + at.width / 2, at.y + at.height / 2]
        await (touch ? page.touchscreen.tap(x, y) : page.mouse.click(x, y))
      }
      await page.goto('/email')
      await page.getByRole('button', { name: /^Promotions/ }).click()
      const row = page.getByRole('button', { name: `Unsubscribe from ${list.sender}` })
      await expect(row).toBeVisible()
      await page.waitForTimeout(500) // the list has finished unfolding
      if (!touch) await row.hover()
      if (process.env.SHOTS) await page.waitForTimeout(300)
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/promo-${name}.png` })
      await press(row)
      await expect.poll(() => asked).toBe(1)

      await page.reload()
      await page.getByRole('button', { name: /^Promotions/ }).click()
      await page.getByText('Half price rope').click()
      const button = page.getByRole('dialog').getByRole('button', { name: 'Unsubscribe', exact: true })
      await expect(button).toBeInViewport({ ratio: 1 })
      await page.waitForTimeout(600) // the sheet has finished sliding up
      if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/promo-${name}-open.png` })
      await press(button)
      await expect.poll(() => asked).toBe(2)
    })
  })
