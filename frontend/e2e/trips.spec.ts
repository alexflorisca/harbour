import { expect, test } from '@playwright/test'
import { editor } from './helpers'

test('add a trip, write a note for it, take it away and put it back', async ({ page }) => {
  await page.goto('/calendar')
  await page.getByRole('button', { name: 'Trips' }).click()
  await page.getByRole('button', { name: 'New trip' }).first().click()
  await page.getByPlaceholder('Where to?').fill('Porto')
  await page.getByRole('button', { name: 'Add trip' }).click()
  await expect(page.getByRole('heading', { name: 'Porto', exact: true })).toBeVisible()
  await expect(page.getByText('Day 1 of 3')).toBeVisible()

  await page.getByRole('button', { name: 'New note' }).last().click()
  await page.getByPlaceholder('Untitled').fill('Packing')
  await (await editor(page)).pressSequentially('Sun hat')
  await expect.poll(async () => (await (await page.request.get('/api/items?q=hat')).json()).items.length).toBe(1)
  await page.goBack()
  await expect(page.getByRole('link', { name: /Packing/ })).toBeVisible()

  await page.getByRole('button', { name: 'Edit trip' }).click()
  await page.getByRole('button', { name: 'Remove trip' }).click()
  await expect(page.getByText('No trips coming up')).toBeVisible()
  await page.getByRole('button', { name: 'Undo' }).click()
  await page.getByRole('link', { name: /Porto/ }).click()
  await expect(page.getByRole('link', { name: /Packing/ })).toBeVisible()
})
