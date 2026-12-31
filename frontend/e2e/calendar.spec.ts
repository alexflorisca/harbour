import { expect, test } from '@playwright/test'
import { format } from 'date-fns'
import { createNote } from './helpers'

// Where the Day view opens.

test('today opens at the time it is now, and other days at their top', async ({ page }) => {
  const evening = new Date()
  evening.setHours(20, 0, 0, 0)
  await page.clock.setFixedTime(evening)
  await page.goto('/calendar')
  const now = page.getByLabel('Now', { exact: true })
  const views = page.getByRole('tablist', { name: 'View' })
  await page.getByRole('tab', { name: 'Day' }).click()
  await expect(now).toBeInViewport()
  await expect(views).not.toBeInViewport()

  // Going on to tomorrow and back stays where it was put.
  await page.getByText('07:00', { exact: true }).first().scrollIntoViewIfNeeded()
  await page.getByRole('button', { name: 'Next day' }).click()
  await page.getByRole('button', { name: 'Previous day' }).click()
  await expect(now).not.toBeInViewport()
})

test('in the morning, today opens at its top', async ({ page }) => {
  const morning = new Date()
  morning.setHours(8, 0, 0, 0)
  await page.clock.setFixedTime(morning)
  await page.goto('/calendar')
  await page.getByRole('tab', { name: 'Day' }).click()
  await expect(page.getByLabel('Now', { exact: true })).toBeVisible()
  await expect(page.getByRole('tab', { name: 'Day' })).toBeInViewport()
})

test('a task or reminder opens over the calendar, which follows what is changed', async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const today = format(new Date(), 'yyyy-MM-dd')
  await request.post('/api/tasks', { data: { text: 'Oil the gate hinges', due: today } })
  const note = await createNote(request, 'Library card', 'Kept in the hall drawer')
  await request.post(`/api/items/${note}/reminders`, { data: { text: 'Renew the library card', due: today } })
  await page.goto('/calendar')
  const task = page.getByRole('button', { name: 'Oil the gate hinges', exact: true })
  const sheet = page.getByRole('dialog', { name: 'Oil the gate hinges' })

  for (const view of ['Upcoming', 'Day']) {
    await page.getByRole('tab', { name: view }).click()
    await task.click()
    await expect(sheet).toBeVisible()
    if (process.env.SHOTS) {
      await page.waitForTimeout(600)
      await page.screenshot({ path: `${process.env.SHOTS}/calendar-task-${view}.png` })
    }
    await page.goBack()
    await expect(sheet).toBeHidden()
    await expect(page.getByRole('tab', { name: view, selected: true })).toBeVisible()
  }
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/calendar-tasks.png` })

  await page.getByRole('button', { name: 'Renew the library card', exact: true }).click()
  await expect(page.getByRole('dialog').getByText('Kept in the hall drawer')).toBeVisible()
  await page.goBack()

  await task.click()
  await sheet.getByRole('button', { name: 'Delete' }).click()
  await expect(sheet).toBeHidden()
  await expect(task).toBeHidden()
  // Other tests count what is due today.
  await request.delete(`/api/items/${note}`)
})
