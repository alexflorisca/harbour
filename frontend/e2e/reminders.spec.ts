import { expect, test } from '@playwright/test'

test('a task keeps the time it was typed with, and the time can be changed or taken off', async ({ page, request }) => {
  await page.goto('/tasks')
  const box = page.getByRole('textbox', { name: /New task/ }).or(page.getByPlaceholder(/New task/))
  await box.fill('call the dentist tomorrow at 3pm')
  await expect(page.getByText('Tomorrow, 15:00')).toBeVisible()
  await box.press('Enter')
  const row = page.getByRole('listitem').filter({ hasText: 'call the dentist' })
  await expect(row.getByRole('button', { name: '15:00' })).toBeVisible()

  await row.getByRole('button', { name: '15:00' }).focus()
  await row.getByLabel('Time', { exact: true }).fill('16:30')
  await expect(row.getByRole('button', { name: '16:30' })).toBeVisible()
  const { alerts } = await (await request.get('/api/alerts')).json()
  expect(alerts.filter((a: { kind: string }) => a.kind === 'task')).toMatchObject([{ title: 'call the dentist', text: '16:30' }])

  await row.getByRole('button', { name: 'Remove time' }).click()
  await expect(row.getByRole('button', { name: '16:30' })).toHaveCount(0)
  await expect(row).toBeVisible()
})

test('a task’s day is picked from the app’s own calendar', async ({ page }) => {
  await page.request.post('/api/tasks', { data: { text: 'Varnish the oars' } })
  await page.goto('/tasks')
  await page.getByText('Varnish the oars').click()
  const task = page.getByRole('dialog', { name: 'Varnish the oars' })
  const picker = page.getByRole('dialog', { name: 'Choose a date' })
  await task.getByRole('button', { name: 'Add date' }).click()
  // Escape closes the calendar, not the task behind it.
  await page.keyboard.press('Escape')
  await expect(picker).toHaveCount(0)
  await expect(task).toBeVisible()
  await task.getByRole('button', { name: 'Add date' }).click()
  await picker.getByRole('button', { name: 'Today' }).click()
  await expect(task.getByRole('button', { name: 'Today' })).toBeVisible()
  await task.getByRole('button', { name: 'Today' }).click()
  await picker.getByRole('button', { name: 'No date' }).click()
  await expect(task.getByRole('button', { name: 'Add date' })).toBeVisible()
})
