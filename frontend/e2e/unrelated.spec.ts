import { expect, test } from '@playwright/test'
import { createNote } from './helpers'

test('something that doesn’t go with a task is taken away, for good, unless undone', async ({ page, request }) => {
  await createNote(request, 'Quayside allotment rent for Mo', 'Plot 12')
  await createNote(request, 'Quayside allotment rent', 'Every March')
  const { id } = await (await request.post('/api/tasks', { data: { text: 'Pay Quayside allotment rent' } })).json()
  const sheet = page.getByRole('dialog', { name: 'Pay Quayside allotment rent' })
  const notes = sheet.getByRole('link', { name: /Quayside/ })
  const shot = (name: string) => process.env.SHOTS && page.screenshot({ path: `${process.env.SHOTS}/${name}.png` })
  await page.setViewportSize({ width: 390, height: 844 })

  await page.goto(`/tasks?task=${id}`)
  await expect(notes).toHaveCount(2)
  await page.waitForTimeout(500)
  await shot('quiet')
  await sheet.getByRole('button', { name: 'Something doesn’t belong?' }).click()
  await shot('choosing')
  await sheet.getByRole('button', { name: 'Take away Quayside allotment rent for Mo', exact: true }).click()
  await expect(page.getByText('Taken away. It won’t show here again.')).toBeVisible()
  await sheet.getByRole('button', { name: 'Done', exact: true }).click()
  await expect(notes).toHaveCount(1)
  await shot('taken')

  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(notes).toHaveCount(2)
  await sheet.getByRole('button', { name: 'Something doesn’t belong?' }).click()
  // The first time's message can still be on its way out, so the server is asked.
  await sheet.getByRole('button', { name: 'Take away Quayside allotment rent for Mo', exact: true }).click()
  const needs = async () => JSON.stringify(await (await request.get(`/api/tasks/${id}/needs`)).json())
  await expect.poll(needs).not.toContain('Quayside allotment rent for Mo')
  await page.reload()
  await expect(notes).toHaveCount(1)
})
