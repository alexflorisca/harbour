import { expect, test, type APIRequestContext } from '@playwright/test'

// What something leads to opens over it, one on top of another, and closing goes back one at a time.

async function note(request: APIRequestContext, title: string, html: string) {
  const { id } = await (await request.post('/api/items', { data: { title, body_html: html } })).json()
  return id as string
}

for (const [device, viewport] of [
  ['phone', { width: 393, height: 851 }],
  ['desktop', { width: 1280, height: 800 }],
] as const) {
  test.describe(device, () => {
    test.use({ viewport })

    test('a note opens over the note that links to it, and closes back to it', async ({ page, request }) => {
      const last = await note(request, `Tap sizes ${device}`, '<p>Fifteen millimetres</p>')
      const middle = await note(request, `Plumbing ${device}`, `<p>See <a href="/?item=${last}">@Tap sizes</a></p>`)
      const first = await note(request, `Bathroom ${device}`, `<p>See <a href="/?item=${middle}">@Plumbing</a></p>`)
      await page.goto('/home')
      await page.goto(`/?item=${first}`)
      await page.getByRole('main').getByText('@Plumbing').click()
      const sheets = page.getByRole('dialog', { name: 'Note' })
      await expect(sheets).toHaveCount(1)
      await expect(sheets.last().getByRole('textbox', { name: 'Title' })).toHaveValue(`Plumbing ${device}`)
      await sheets.last().getByText('@Tap sizes').click()
      await expect(sheets).toHaveCount(2)
      await expect(sheets.last().getByText('Fifteen millimetres')).toBeVisible()

      // Escape closes only the one on top, and so does going back.
      await page.keyboard.press('Escape')
      await expect(sheets).toHaveCount(1)
      await page.goBack()
      await expect(sheets).toHaveCount(0)
      await expect(page).toHaveURL(new RegExp(`\\?item=${first}$`))

      // What is written in one is kept.
      await page.getByRole('main').getByText('@Plumbing').click()
      await sheets.getByRole('textbox', { name: 'Title' }).fill(`Pipes ${device}`)
      await sheets.getByRole('button', { name: 'Close' }).click()
      await expect(sheets).toHaveCount(0)
      await expect.poll(async () => (await (await request.get(`/api/items/${middle}`)).json()).title).toBe(`Pipes ${device}`)

      // Any sooner, and the editor takes it for a double click.
      await page.waitForTimeout(600)
      await page.getByRole('main').getByText('@Plumbing').click()
      await sheets.getByRole('button', { name: 'Open the page' }).click()
      await expect(sheets).toHaveCount(0)
      await expect(page).toHaveURL(new RegExp(`\\?item=${middle}$`))
    })

    test('a task opens over the page it’s on, and its note over the task', async ({ page, request }) => {
      const from = await note(request, `Boiler ${device}`, '<p>Pressure 1.4 bar</p>')
      const today = new Date().toLocaleDateString('en-CA')
      const { id } = await (await request.post('/api/tasks', { data: { text: `Bleed the radiators ${device}`, due: today, item_id: from } })).json()
      await page.goto(`/home?task=${id}`)
      const task = page.getByRole('dialog', { name: `Bleed the radiators ${device}` })
      await task.getByText(`Boiler ${device}`).click()
      const over = page.getByRole('dialog', { name: 'Note' })
      await expect(over.getByText('Pressure 1.4 bar')).toBeVisible()
      // Both are in the address, so both are there after a reload.
      await page.reload()
      await expect(over.getByText('Pressure 1.4 bar')).toBeVisible()
      await over.getByRole('button', { name: 'Close' }).click()
      await expect(over).toHaveCount(0)
      await task.getByRole('button', { name: 'Close' }).click()
      await expect(task).toHaveCount(0)
      await expect(page).toHaveURL(/\/home$/)
    })
  })
}
