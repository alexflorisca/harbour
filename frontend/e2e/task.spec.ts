import { expect, test } from '@playwright/test'
import { createNote } from './helpers'

// A task, opened: what helps get it done, and changing it. Only the emails are pretended.

// Numbers are read as ones from here.
test.use({ timezoneId: 'Europe/London', locale: 'en-GB' })

const LINK = 'https://mail.google.com/mail/#all/18c1f0a2b3c4d5e6'
const email = (title: string, more: object = {}) => ({
  title,
  from: 'Northwind Insurance',
  at: '2026-12-01T09:00:00Z',
  link: LINK,
  ...more,
})

for (const [device, viewport] of [
  ['phone', { width: 390, height: 844 }],
  ['desktop', { width: 1280, height: 800 }],
] as const)
  test(`a task opens with what helps get it done, on a ${device}`, async ({ page, request }) => {
    const shot = (name: string) => process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/task-${device}-${name}.png` })
    await page.setViewportSize(viewport)
    const name = device === 'phone' ? 'Harriet Lund' : 'Imogen Lund'
    await request.post('/api/contacts/own', {
      data: { name, org: '', phones: ['07700 900123'], emails: [] },
    })
    const note = await createNote(request, `Northwind car insurance ${device}`, 'Two drivers at most')
    const text = `Add ${name} to Northwind car insurance ${device}`
    const { id } = await (await request.post('/api/tasks', { data: { text } })).json()
    await page.route('**/needs', async (r) => {
      const real = await (await r.fetch()).json()
      const phone = email('Adding a driver')
      await r.fulfill({
        json: {
          ...real,
          organisations: [{ name: 'Northwind', phone: '0808 157 0123', email: phone }],
          emails: [phone, email('Your policy renews soon', { link: `${LINK}7`, at: '2026-11-03T09:00:00Z' })],
          files: [email('Car policy 2026.pdf')],
        },
      })
    })

    await page.goto('/tasks')
    await page
      .getByText('Northwind car insurance', { exact: false })
      .filter({ hasText: device })
      .first()
      .click({ position: { x: 5, y: 8 } })
    const sheet = page.getByRole('dialog', { name: text })
    await expect(sheet.getByRole('link', { name: '07700 900123' })).toHaveAttribute('href', 'tel:07700900123')
    await expect(sheet.getByRole('link', { name: '0808 157 0123' })).toHaveAttribute('href', 'tel:+448081570123')
    await expect(sheet.getByRole('link', { name: /Adding a driver/ })).toBeVisible()
    await expect(sheet.getByRole('link', { name: `Northwind car insurance ${device}` })).toHaveAttribute('href', `/?item=${note}`)
    await page.waitForTimeout(600)
    await shot('open')

    // The person opens over it, and Escape closes only them.
    await sheet.getByRole('link', { name, exact: true }).click()
    const person = page.getByRole('dialog', { name, exact: true })
    await expect(person).toBeVisible()
    await page.keyboard.press('Escape')
    await expect(person).toBeHidden()
    await expect(sheet).toBeVisible()

    // The note is a page of its own, and Back returns to the task.
    await sheet.getByRole('link', { name: `Northwind car insurance ${device}` }).click()
    await expect(page.locator('.ProseMirror')).toContainText('Two drivers')
    await page.goBack()
    await expect(sheet).toBeVisible()

    await sheet.getByLabel('Add a subtask').fill('Find licence number')
    await page.keyboard.press('Enter')
    await expect(sheet.getByText('Find licence number')).toBeVisible()

    await sheet.getByTitle('Change the words').click({ position: { x: 3, y: 8 } })
    await page.keyboard.press('Control+A')
    await page.keyboard.type(`Ring the garage ${device}`)
    await page.keyboard.press('Enter')
    const changed = page.getByRole('dialog', { name: `Ring the garage ${device}` })
    await expect(changed).toBeVisible()
    await changed.getByRole('button', { name: 'Mark done' }).first().click()
    await expect(changed).toBeHidden()
    await expect(page.getByText(`Done: Ring the garage ${device}`)).toBeVisible()
    await expect.poll(async () => (await (await request.get('/api/tasks')).json()).some((t: { id: string }) => t.id === id)).toBe(false)
  })

test('a task with nothing to go with it is only the task', async ({ page, request }) => {
  await request.post('/api/tasks', { data: { text: 'Paint the shed' } })
  await page.goto('/tasks')
  await page.getByRole('button', { name: 'Paint the shed' }).click()
  const sheet = page.getByRole('dialog', { name: 'Paint the shed' })
  await expect(sheet.getByText('Subtasks')).toBeVisible()
  await page.waitForLoadState('networkidle')
  await expect(sheet.getByRole('heading', { level: 3 })).toHaveText(['Subtasks'])
  await page.waitForTimeout(500)
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/task-plain.png` })
  await page.keyboard.press('Escape')
  await expect(sheet).toBeHidden()
  await expect(page).toHaveURL(/\/tasks$/)
})
