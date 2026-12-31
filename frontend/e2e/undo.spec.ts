import { expect, test } from '@playwright/test'
import { createNote } from './helpers'

// What goes at a single tap can be brought back.

test('notes moved together each go back to the notebook they came from', async ({ page, request }) => {
  const notebook = async (name: string) => (await (await request.post('/api/notebooks', { data: { name } })).json()).id as string
  const [from, to] = [await notebook('Shed'), await notebook('Loft')]
  const [a, b] = [await createNote(request, 'Paint tins', 'Two left.'), await createNote(request, 'Old lamps', 'Rewire them.')]
  await request.patch(`/api/items/${a}`, { data: { notebook_id: from } })
  const where = async (id: string) => (await (await request.get(`/api/items/${id}`)).json()).notebook_id

  await page.goto('/?view=notes')
  await page.getByRole('button', { name: 'Select items' }).click()
  await page.getByText('Paint tins').click()
  await page.getByText('Old lamps').click()
  await page.getByRole('button', { name: 'Move to notebook' }).click()
  await page.getByRole('menuitem', { name: 'Loft' }).click()
  await expect(page.getByText('Moved 2 items')).toBeVisible()
  expect([await where(a), await where(b)]).toEqual([to, to])
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect.poll(async () => [await where(a), await where(b)]).toEqual([from, null])
})

test('a note moved to trash from its own menu comes back', async ({ page, request }) => {
  const id = await createNote(request, 'Boat licence', 'Renew in June.')
  await page.goto(`/?item=${id}`)
  await page.getByRole('button', { name: 'More', exact: true }).last().click()
  await page.getByRole('menuitem', { name: 'Move to trash' }).click()
  await page.getByRole('button', { name: 'Undo' }).click()
  await page.goto('/?view=notes')
  await expect(page.getByText('Boat licence')).toBeVisible()
})

test.describe('on a phone', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 390, height: 800 } })

  test('a saved search can be seen to be removed, and brought back', async ({ page, request }) => {
    await request.post('/api/searches', { data: { name: 'Boat things', query: 'boat' } })
    await page.goto('/tasks')
    await page.getByRole('button', { name: 'Open menu' }).tap()
    const remove = page.getByRole('button', { name: 'Remove saved search Boat things' })
    await expect(remove).toHaveCSS('opacity', '1')
    await remove.tap()
    await expect(remove).toHaveCount(0)
    await page.getByRole('button', { name: 'Undo' }).tap()
    await expect(remove).toBeVisible()
  })

  test('a reminder can be deleted and brought back', async ({ page, request }) => {
    const id = await createNote(request, 'Boiler', 'Serviced in May.')
    await request.post(`/api/items/${id}/reminders`, { data: { due: '2030-05-01', text: 'Book the next service' } })
    await page.goto(`/?item=${id}`)
    const remove = page.getByRole('button', { name: 'Delete reminder' })
    if (!(await remove.isVisible())) await page.getByRole('button', { name: 'Notebook, tags and reminders' }).tap()
    await expect(remove).toHaveCSS('opacity', '1')
    await remove.tap()
    await expect(page.getByText('Book the next service')).toHaveCount(0)
    await page.getByRole('button', { name: 'Undo' }).tap()
    await expect(page.getByText('Book the next service')).toBeVisible()
  })
})
