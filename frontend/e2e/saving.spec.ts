import { expect, test, type Page } from '@playwright/test'
import { createNote, editor } from './helpers'

test.describe('a note’s text is never lost', () => {
  const failing = (page: Page) =>
    page.route('**/api/items/*', (route) =>
      route.request().method() === 'PATCH' ? route.fulfill({ status: 500, json: { detail: 'Internal error' } }) : route.continue(),
    )

  test('typed while Harbour can’t save, it is saved on coming back to the note', async ({ page, request }) => {
    const id = await createNote(request, 'Train journey', 'Seat 12.')
    await createNote(request, 'Somewhere else', 'Another note.')
    await page.clock.install()
    await page.goto(`/?item=${id}`)
    const body = await editor(page)
    await failing(page)
    await page.keyboard.press('ControlOrMeta+End')
    await body.pressSequentially(' Change at Crewe.')
    // Time runs on until every retry is used up. Each waits for a real answer, which a set number of steps can outrun.
    await expect(async () => {
      await page.clock.runFor(1000)
      await expect(page.getByText('Not saved').first()).toBeVisible({ timeout: 100 })
    }).toPass({ intervals: [50] })

    await page.unrouteAll()
    await page
      .getByRole('button', { name: /Somewhere else/ })
      .first()
      .click()
    await expect(page.locator('.ProseMirror')).toContainText('Another note.')
    await page
      .getByRole('button', { name: /Train journey/ })
      .first()
      .click()
    await expect.poll(async () => (await (await request.get(`/api/items/${id}`)).json()).body_text).toContain('Change at Crewe.')
    await expect(page.locator('.ProseMirror')).toContainText('Change at Crewe.')
  })

  test('changed on two devices at once, both versions are kept', async ({ page, browser, request }) => {
    const id = await createNote(request, 'Shared list', 'Milk.')
    const phone = await (await browser.newContext()).newPage()
    await Promise.all([page.goto(`/?item=${id}`), phone.goto(`/?item=${id}`)])
    const [here, there] = [await editor(page), await editor(phone)]
    for (const [p, body, text] of [
      [phone, there, ' Eggs from the phone.'],
      [page, here, ' Bread from the laptop.'],
    ] as const) {
      await p.keyboard.press('ControlOrMeta+End')
      await body.pressSequentially(text)
      if (p === phone) await expect.poll(async () => (await (await request.get(`/api/items/${id}`)).json()).body_text).toContain('Eggs')
    }
    await expect(page.getByText('This note was changed elsewhere')).toBeVisible()
    await expect(here).toContainText('Eggs from the phone.')
    const kept = (await (await request.get('/api/items?q="bread from the laptop"')).json()).items
    expect(kept.map((n: { title: string }) => n.title)).toEqual(['Shared list (conflict copy)'])
    await phone.context().close()
  })
})
