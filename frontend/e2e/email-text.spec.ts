import { expect, test } from '@playwright/test'

// An email opened from search, which shows its text. The emails are pretended.

const long = `https://track.example.com/3ts/northwindwellbeing.bookings.example.com%2Fp%2Fbook-online/${'a1B2c3'.repeat(12)}`
const lines = ['Hello Sam', 'See you on Friday at 3:00pm.', `Online booking -\n${long}`, 'Manage your preferences\nhttps://book.example.com/p/1']

for (const width of [360, 1280])
  test(`a long web address in an email stays on the page, ${width}px wide`, async ({ page, request }) => {
    await page.setViewportSize({ width, height: 800 })
    const note = await (await request.post('/api/items', { data: { kind: 'note', title: 'Appointment on Friday' } })).json()
    const { id } = note
    const email = { link: 'https://mail.google.com/mail/#all/18c1f0a2b3c4d5e6', from: 'Northwind', body: lines.join('\n\n') }
    await page.route(`**/api/items/${id}`, (r) =>
      r.fulfill({ json: { ...note, kind: 'document', source: 'gmail', extracted_text: lines.join('\n\n'), email } }),
    )
    await page.route(`**/api/items/${id}/written-before`, (r) => r.fulfill({ json: [{ ...note, id: 'b'.repeat(32), title: 'Your last appointment' }] }))
    await page.goto(`/?item=${id}`)

    const link = page.getByRole('link', { name: /^track\.example\.com/ })
    await expect(link).toHaveAttribute('href', long)
    await expect(link).toBeInViewport({ ratio: 1 })
    await expect(page.getByRole('link', { name: 'book.example.com/p/1' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Related' })).toBeVisible()
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/email-${width}.png` })

    // Searched for by a part of the address that is usually left out, it's written out in full, and still fits.
    await page.goto(`/?item=${id}&q=bookings`)
    await expect(page.locator('mark').first()).toBeVisible()
    const over = await page.evaluate(() =>
      [...document.querySelectorAll('a')].filter((a) => a.getBoundingClientRect().right > innerWidth + 1).map((a) => a.textContent),
    )
    expect(over).toEqual([])
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/email-found-${width}.png` })
  })
