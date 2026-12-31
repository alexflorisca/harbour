import { expect, test } from '@playwright/test'
import { createNote } from './helpers'

const PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
  'base64',
)

test('a picture in a note is saved from a right-click', async ({ page, request }) => {
  const id = await createNote(request, 'Paint colours', 'For the hall.')
  const added = await request.post(`/api/items/${id}/attachments`, {
    multipart: { files: { name: 'hall blue.png', mimeType: 'image/png', buffer: PNG } },
  })
  const [{ url }] = await added.json()
  await request.patch(`/api/items/${id}`, { data: { body_html: `<p>For the hall.</p><img src="${url}">` } })
  await page.goto(`/?item=${id}`)
  await page.locator('.ProseMirror img').click({ button: 'right' })
  const saved = page.waitForEvent('download')
  await page.getByRole('menuitem', { name: 'Save picture' }).click()
  expect((await saved).suggestedFilename()).toBe('hall blue.png')
})

test('a PDF is saved from its note’s menu', async ({ page, request }) => {
  const pdf = Buffer.from('%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj 2 0 obj<</Type/Pages/Kids[]/Count 0>>endobj\ntrailer<</Root 1 0 R>>')
  const up = await request.post('/api/upload', { multipart: { files: { name: 'boiler manual.pdf', mimeType: 'application/pdf', buffer: pdf } } })
  const [id] = (await up.json()).ids
  await page.goto(`/?item=${id}`)
  await page.getByRole('button', { name: 'More', exact: true }).click()
  const saved = page.waitForEvent('download')
  await page.getByRole('menuitem', { name: 'Save PDF' }).click()
  expect((await saved).suggestedFilename()).toBe('boiler manual.pdf')
})

test('clicking a link in a note offers to open it, and typing puts the offer away', async ({ page, request, context }) => {
  await context.route('https://kettles.example/**', (route) => route.fulfill({ contentType: 'text/html', body: '<h1>Kettles</h1>' }))
  const id = await createNote(request, 'Kettles', 'See <a href="https://kettles.example/best">the best ones</a> first.')
  await page.goto(`/?item=${id}`)
  const link = page.locator('.ProseMirror a')
  const open = page.getByRole('button', { name: 'Open kettles.example' })
  await link.click()
  await expect(open).toBeVisible()
  await page.keyboard.type('x')
  await expect(open).toHaveCount(0)
  // Any sooner would be a double-click, which selects a word.
  await page.waitForTimeout(600)
  await link.click()
  const opened = context.waitForEvent('page')
  await open.click()
  await expect((await opened).getByRole('heading', { name: 'Kettles' })).toBeVisible()
})
