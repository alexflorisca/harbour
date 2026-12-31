import { expect, test } from '@playwright/test'
import { createNote } from './helpers'

test('the export has everything unless something is unticked', async ({ page, request }) => {
  await createNote(request, 'Loft insulation', 'Quote is due.')
  await request.post('/api/tasks', { data: { text: 'Ring the roofer' } })
  await page.goto('/settings?tab=data')
  const everything = page.getByRole('link', { name: 'Download everything' })
  await expect(everything).toHaveAttribute('href', /\/api\/export$/)
  for (const box of await page.getByRole('group', { name: 'What to include' }).getByRole('checkbox').all()) await expect(box).toBeChecked()

  await page.getByRole('checkbox', { name: /^Tasks/ }).uncheck()
  const ticked = page.getByRole('link', { name: 'Download what’s ticked' })
  await expect(ticked).toHaveAttribute('href', /\/api\/export\?leave_out=tasks$/)
  const download = page.waitForEvent('download')
  await ticked.click()
  expect((await download).suggestedFilename()).toMatch(/^harbour-export-.*\.zip$/)

  await page.getByRole('checkbox', { name: /^Tasks/ }).check()
  await expect(everything).toBeVisible()
})

test('an export brought back in is all there, once', async ({ page, request }) => {
  const id = await createNote(request, 'Shed roof', 'Felt and battens.')
  await request.post('/api/tasks', { data: { text: 'Measure the shed' } })
  const zip = await (await request.get('/api/export')).body()
  for (const permanent of [false, true]) await request.delete(`/api/items/${id}?permanent=${permanent}`)
  for (const t of await (await request.get('/api/tasks')).json()) await request.delete(`/api/tasks/${t.id}`)

  await page.goto('/settings?tab=import')
  await page.getByRole('button', { name: 'Harbour', exact: true }).click()
  const bringBack = () => page.getByLabel('Harbour files').setInputFiles({ name: 'export.zip', mimeType: 'application/zip', buffer: zip })
  await bringBack()
  await expect(page.getByText(/Brought in \d+ notes?/).first()).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText(/Also brought in: .*tasks?/).first()).toBeVisible()
  await bringBack()
  await expect(page.getByText('Nothing new: you already have what’s in it.')).toBeVisible({ timeout: 15_000 })

  await page.goto('/tasks')
  await expect(page.getByText('Measure the shed')).toHaveCount(1)

  await page.goto('/settings?tab=import')
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await page.getByRole('button', { name: 'Undo import' }).click()
  await expect(page.getByText('Undone. Its notes are in the trash.')).toBeVisible()
  expect(await (await request.get('/api/tasks')).json()).toEqual([])
})
