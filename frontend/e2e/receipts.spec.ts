import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

/** A PDF of one page with these lines on it. */
function pdf(lines: string[]): Buffer {
  const text = `BT /F1 12 Tf 40 780 Td 16 TL ${lines.map((l) => `(${l}) Tj T*`).join(' ')} ET`
  const objects = [
    '<</Type/Catalog/Pages 2 0 R>>',
    '<</Type/Pages/Kids[3 0 R]/Count 1>>',
    '<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>',
    `<</Length ${text.length}>>stream\n${text}\nendstream`,
    '<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>',
  ]
  return Buffer.from(`%PDF-1.4\n${objects.map((o, i) => `${i + 1} 0 obj${o}endobj`).join('\n')}\ntrailer<</Root 1 0 R>>`)
}

async function openReceipts(page: Page, request: APIRequestContext) {
  const { receipts_notebook } = await (await request.get('/api/settings')).json()
  await page.goto(`/?notebook=${receipts_notebook}`)
  return page.getByRole('main').filter({ hasText: 'Add a receipt' })
}

test('a receipt uploaded beside the list opens filled in', async ({ page, request }) => {
  const empty = await openReceipts(page, request)
  const chooser = page.waitForEvent('filechooser')
  await empty.getByRole('button', { name: 'Upload receipt' }).click()
  await (await chooser).setFiles({
    name: 'scan.pdf',
    mimeType: 'application/pdf',
    // Nothing here says "receipt" but the page it was added on.
    buffer: pdf(['Harbour Hardware', 'Brass hooks and picture wire', 'Thank you, see you again soon']),
  })
  // Named after its shop, in the receipt's own view rather than the note editor.
  await expect(page.getByRole('main').getByLabel('Title', { exact: true })).toHaveValue('Harbour Hardware', { timeout: 15_000 })
  await expect(page.getByRole('button', { name: 'Show the scan' })).toBeVisible()
})

test('New receipt starts an empty one, and the buttons on this page say so', async ({ page, request }) => {
  const empty = await openReceipts(page, request)
  await expect(page.getByRole('button', { name: 'New note' })).toHaveCount(0)
  await empty.getByRole('button', { name: 'New receipt' }).click()
  await expect(page.getByLabel('Shop', { exact: true })).toHaveValue('')
  await page.goto('/?view=notes')
  await expect(page.getByRole('main').getByRole('button', { name: 'New note' })).toBeVisible()
})

test.describe('on a tablet', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 1180, height: 820 } })
  test('it says Scan', async ({ page, request }) => {
    const empty = await openReceipts(page, request)
    await expect(empty.getByRole('button', { name: 'Scan receipt' })).toBeVisible()
    await expect(empty.getByRole('button', { name: 'Upload receipt' })).toHaveCount(0)
  })
})
