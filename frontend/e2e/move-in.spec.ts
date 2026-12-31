import { expect, test } from '@playwright/test'
import { mkdirSync, mkdtempSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

test('an Obsidian vault comes in from its folder, linked, and can be undone', async ({ page }) => {
  const vault = join(mkdtempSync(join(tmpdir(), 'vault-')), 'Allotment')
  mkdirSync(join(vault, 'Beds'), { recursive: true })
  mkdirSync(join(vault, '.obsidian'))
  writeFileSync(join(vault, '.obsidian', 'app.json'), '{}')
  writeFileSync(join(vault, 'Spring plan.md'), 'Start with [[Tomatoes|the tomatoes]].\n- [ ] Order compost\n- [x] Clean pots\n')
  writeFileSync(join(vault, 'Beds', 'Tomatoes.md'), '---\ntags: [veg]\n---\nSow in March, under ==glass==.\n')
  writeFileSync(join(vault, 'Layout.canvas'), '{}')

  await page.goto('/settings?tab=import')
  await page.getByRole('button', { name: 'Obsidian' }).click()
  await expect(page.getByRole('button', { name: 'Choose the folder' })).toBeVisible()
  await page.getByLabel('Obsidian folder').setInputFiles(vault)
  await expect(page.getByText('Brought in 2 notes to Allotment, Beds')).toBeVisible({ timeout: 15_000 })
  await expect(page.getByText('Left out: 1 Obsidian canvas.')).toBeVisible()

  await page.goto('/library')
  await page.getByText('Spring plan').first().click()
  await expect(page.locator('.ProseMirror li[data-checked]')).toHaveCount(2)
  await page.locator('.ProseMirror').getByText('the tomatoes').click()
  await expect(page.getByRole('dialog', { name: 'Note' }).locator('.ProseMirror')).toContainText('Sow in March, under glass.')

  await page.goto('/settings?tab=import')
  await page.getByRole('button', { name: 'Undo', exact: true }).click()
  await page.getByRole('button', { name: 'Undo import' }).click()
  await expect(page.getByText('Undone. Its notes are in the trash.')).toBeVisible()
  await page.goto('/library')
  await expect(page.getByText('Spring plan')).toHaveCount(0)
})

test('connecting Evernote goes there and back, and says why when it doesn’t work', async ({ page }) => {
  // Evernote itself is played by the answers here.
  let refuse = true
  await page.route('**/api/import/evernote', (r) => r.fulfill({ json: { url: '/settings/evernote?code=one&state=two' } }))
  await page.route('**/api/import/evernote/finish', (r) => {
    expect(r.request().postDataJSON()).toEqual({ state: 'two', code: 'one' })
    return refuse
      ? r.fulfill({ status: 400, json: { detail: 'That sign-in has run out.' } })
      : r.fulfill({ status: 202, json: { id: 'x' } })
  })
  const connect = async () => {
    await page.getByRole('button', { name: 'Evernote', exact: true }).click()
    await page.getByRole('button', { name: 'Connect Evernote' }).click()
  }
  await page.goto('/settings?tab=import')
  await connect()
  await expect(page.getByText('That sign-in has run out.')).toBeVisible()
  await page.getByRole('button', { name: 'Back to Import' }).click()
  refuse = false
  await connect()
  await expect(page.getByText('Your notes are coming in.')).toBeVisible()
  await expect(page).toHaveURL(/tab=import/)
})
